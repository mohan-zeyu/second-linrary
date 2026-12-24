/*
 * rvvcost: QEMU plugin that estimates where the cycles of an RVV program go on a real core.
 *
 *   qemu-riscv64 -plugin librvvcost.so,table=costs/x60.tsv,vlen=256,l1=32:4,l2=512:16[,syms=20] -d plugin -D out ./program
 *
 * An instruction count charges "1" for vle64.v, vlseg2e64.v and vrgather.vv at LMUL 4 alike.  This plugin charges every executed
 * vector instruction the reciprocal throughput that was MEASURED on the core for its mnemonic, element width and register group
 * (costs/<core>.tsv, made by make_costs.py from the pages of rvv-bench).  There are two measurements, with full vectors and with one
 * element; in between it interpolates, by the number of registers that vl reaches or, for segment, strided and indexed accesses, by the
 * number of elements.  It also simulates the data caches on the real addresses: L1 and L2 with LRU, write-back, write-allocate, 64-byte
 * lines, and a TLB of 64 entries for 4 KiB pages.
 *
 * Output:
 *   insns     executed instructions, in total and per group: salu, smem (scalar memory), vset, vload, vstore, varith
 *   cycles    the cost of each group; serial = their sum
 *   mem       cache lines touched, L1 misses, L2 misses, dirty L2 evictions, TLB misses, bytes from and to DRAM
 *   sym       (syms=N) the N most expensive functions
 *
 * What it does not know: latencies, dependencies, overlap of units, prefetching, and the time a cache miss takes.  Scalar
 * instructions get fixed costs (scalar=alu:memory:fp:branch), which are assumptions.  Use it for the ratio between two versions of a
 * program, never as a prediction of time.  It is made for programs with one thread: there is one vector length and one set of caches.
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <glib.h>
#include <qemu-plugin.h>

QEMU_PLUGIN_EXPORT int qemu_plugin_version = QEMU_PLUGIN_VERSION;

enum { SALU, SMEM, VSET, VLOAD, VSTORE, VARITH, GROUPS };
static const char *const group_name[GROUPS] = { "salu", "smem", "vset", "vload", "vstore", "varith" };

typedef struct { float cost[4][7], one[4][7]; } Row;    /* [log2(element bytes)][mf8 mf4 mf2 m1 m2 m4 m8], < 0: not measured;
                                                           one: with vl = 1 */

typedef struct {
  char *name;
  uint64_t insns, l1_misses, l2_misses;
  double cycles, group[GROUPS];
} Symbol;

typedef struct {
  char *mnemonic;
  const Row *row;
  float fixed;                                          /* cost that does not depend on vtype, or -1 */
  int group;
  int eew;                                              /* log2(bytes) of the width in the instruction, or -1: it is SEW */
  int per_element;                                      /* segment, strided, indexed: vl counts in elements, not registers */
  int warned;
  uint32_t code;
  Symbol *symbol;
} Insn;

static GHashTable *rows, *symbols, *warnings;
static int max_symbols;
static double cost_alu = 0.5, cost_memory = 1, cost_fp = 1, cost_branch = 1, cost_division = 12;

static uint64_t insns[GROUPS];
static double cycles[GROUPS];

/* ---- vector state, followed at every vset{i}vl{i} ---- */

static int vlen = 128, sew, lmul = 3;                   /* log2(element bytes); index of the columns of Row */
static uint64_t vl;
static struct qemu_plugin_register *x_register[32];
static GByteArray *register_bytes;

static uint64_t read_x(int r)
{
  uint64_t v = 0;
  g_byte_array_set_size(register_bytes, 0);
  if (x_register[r] && qemu_plugin_read_register(x_register[r], register_bytes) && register_bytes->len >= 8) memcpy(&v, register_bytes->data, 8);
  return v;
}

static void charge(Insn *in, double cost)
{
  insns[in->group]++;
  cycles[in->group] += cost;
  if (in->symbol) { in->symbol->insns++; in->symbol->cycles += cost; in->symbol->group[in->group] += cost; }
}

static void exec_vset(unsigned int cpu, void *data)
{
  Insn *in = data;
  int form = in->code >> 30, rd = (in->code >> 7) & 31, rs1 = (in->code >> 15) & 31, l;
  uint32_t vtype = (in->code >> 20) & (form == 3 ? 0x3ff : 0x7ff);
  uint64_t vlmax, avl;

  charge(in, cost_alu);
  if (form == 2) return;                                /* vsetvl, vtype in a register: only used to restore a context */
  sew = (vtype >> 3) & 7;
  l = vtype & 7;
  lmul = l < 4 ? 3 + l : l - 5;
  vlmax = (uint64_t) vlen >> (3 + sew);
  vlmax = lmul >= 3 ? vlmax << (lmul - 3) : vlmax >> (3 - lmul);
  if (form == 3) avl = rs1;                             /* vsetivli */
  else if (rs1 != 0) avl = read_x(rs1);
  else if (rd != 0) avl = vlmax;
  else return;                                          /* vsetvli x0, x0: vl stays */
  vl = avl < vlmax ? avl : vlmax;
}

static void exec_vector(unsigned int cpu, void *data)
{
  Insn *in = data;
  double full, reached = vl < 1 ? 1 : (double) vl;      /* in registers or elements */
  int width = sew, l = lmul;
  float cost, one;

  if (in->fixed >= 0) { charge(in, in->fixed); return; }
  if (in->eew >= 0) { l += in->eew - sew; width = in->eew; }
  l = l < 0 ? 0 : l > 6 ? 6 : l;
  width &= 3;
  cost = in->row ? in->row->cost[width][l] : -1;
  one = in->row ? in->row->one[width][l] : -1;
  if (cost < 0) {                                       /* not in the table: one cycle per register, and say so */
    cost = one = l > 3 ? 1 << (l - 3) : 1;
    if (!in->warned) {
      char *text = g_strdup_printf("no cost for %s e%d column %d\n", in->mnemonic, 8 << width, l);
      in->warned = 1;
      if (g_hash_table_add(warnings, text)) qemu_plugin_outs(text);
    }
  }
  full = (double) (vlen >> (3 + width)) * (l >= 3 ? 1 << (l - 3) : 1.0 / (1 << (3 - l)));
  if (!in->per_element && l > 3) {
    reached = ceil(reached / (vlen >> (3 + width)));
    full = 1 << (l - 3);
  }
  charge(in, reached >= full ? cost : one + (cost - one) * (reached - 1) / (full - 1));
}

static void exec_scalar(unsigned int cpu, void *data)
{
  Insn *in = data;
  charge(in, in->fixed);
}

/* ---- caches ---- */

typedef struct { uint64_t line, used; uint8_t dirty, valid; } Way;
typedef struct { int sets, ways; Way *way; } Cache;
static Cache l1, l2;
static uint64_t now, l1_accesses, l1_misses, l2_misses, l2_writebacks, tlb_misses;
static uint64_t misaligned;                             /* vector elements at addresses that are not multiples of their size: some cores trap */
#define TLB_ENTRIES 64
static uint64_t tlb_page[TLB_ENTRIES], tlb_used[TLB_ENTRIES], last_page = ~0ull, last_line = ~0ull;
static int last_store;

static void cache_init(Cache *c, long kilobytes, int ways)
{
  c->ways = ways;
  c->sets = (int) (kilobytes * 1024 / 64 / ways);
  c->way = g_new0(Way, (size_t) c->sets * ways);
}

/* 1: hit.  0: miss, the line is filled in; a dirty line that had to go is reported in *evicted, else ~0. */
static int cache_access(Cache *c, uint64_t line, int store, uint64_t *evicted)
{
  Way *set = c->way + (line % c->sets) * c->ways;
  int victim = 0, i;

  *evicted = ~0ull;
  for (i = 0; i < c->ways; i++) {
    if (set[i].valid && set[i].line == line) { set[i].used = ++now; set[i].dirty |= store; return 1; }
    if (!set[i].valid) victim = i;
    else if (set[victim].valid && set[i].used < set[victim].used) victim = i;
  }
  if (set[victim].valid && set[victim].dirty) *evicted = set[victim].line;
  set[victim] = (Way) { line, ++now, (uint8_t) store, 1 };
  return 0;
}

static void tlb_access(uint64_t page)
{
  int victim = 0, i;

  if (page == last_page) return;
  last_page = page;
  for (i = 0; i < TLB_ENTRIES; i++) {
    if (tlb_page[i] == page + 1) { tlb_used[i] = ++now; return; }
    if (tlb_used[i] < tlb_used[victim]) victim = i;
  }
  tlb_misses++;
  tlb_page[victim] = page + 1;
  tlb_used[victim] = ++now;
}

static void memory_access(unsigned int cpu, qemu_plugin_meminfo_t info, uint64_t address, void *data)
{
  Insn *in = data;
  uint64_t line = address >> 6, evicted, evicted2;
  int store = qemu_plugin_mem_is_store(info);

  if ((in->group == VLOAD || in->group == VSTORE) && (address & ((1u << qemu_plugin_mem_size_shift(info)) - 1))) misaligned++;
  if (line == last_line && (last_store || !store)) return;
  last_line = line;
  last_store = store;
  l1_accesses++;
  tlb_access(address >> 12);
  if (cache_access(&l1, line, store, &evicted)) return;
  l1_misses++;
  if (in->symbol) in->symbol->l1_misses++;
  if (evicted != ~0ull) {
    cache_access(&l2, evicted, 1, &evicted2);
    if (evicted2 != ~0ull) l2_writebacks++;
  }
  if (!cache_access(&l2, line, 0, &evicted2)) {
    l2_misses++;
    if (in->symbol) in->symbol->l2_misses++;
  }
  if (evicted2 != ~0ull) l2_writebacks++;
}

/* ---- translation: classify each instruction once ---- */

static Symbol *symbol_of(struct qemu_plugin_insn *insn)
{
  const char *name = qemu_plugin_insn_symbol(insn);
  Symbol *s;

  if (!name) name = "?";
  s = g_hash_table_lookup(symbols, name);
  if (!s) { s = g_new0(Symbol, 1); s->name = g_strdup(name); g_hash_table_insert(symbols, s->name, s); }
  return s;
}

static const Row *row_of(const char *mnemonic) { return g_hash_table_lookup(rows, mnemonic); }

static void classify_vector_memory(Insn *in, char *name, size_t size)
{
  static const int width_of[8] = { 0, 0, 0, 0, 0, 1, 2, 3 };
  uint32_t code = in->code;
  int width = width_of[(code >> 12) & 7], mode = (code >> 26) & 3, fields = (code >> 29) + 1, unit = (code >> 20) & 31;
  const char *way = in->group == VLOAD ? "l" : "s";

  in->per_element = mode != 0 || fields > 1;
  if (mode == 0 && unit == 8) {                         /* vl1r.v, vs8r.v ...: like the unit-stride access of that group */
    static const int column[9] = { 0, 3, 4, 0, 5, 0, 0, 0, 6 };
    snprintf(name, size, "v%se8.v", way);
    in->fixed = row_of(name) ? row_of(name)->cost[0][column[fields]] : fields;
    return;
  }
  if (mode == 0 && unit == 11) {                        /* vlm.v, vsm.v */
    snprintf(name, size, "v%se8.v", way);
    in->fixed = row_of(name) ? row_of(name)->cost[0][3] : 1;
    return;
  }
  /* rvv-bench has no indexed accesses: they are charged like strided ones, a lower bound */
  if (mode == 1 || mode == 3) width = 3;
  in->eew = width;
  if (fields > 1) snprintf(name, size, "v%s%sseg%de%d.v", way, mode ? "s" : "", fields, 8 << width);
  else snprintf(name, size, "v%s%se%d.v", way, mode ? "s" : "", 8 << width);
}

static void classify_vector(Insn *in, struct qemu_plugin_insn *insn)
{
  static const char *const alias[][2] = {               /* pseudo-instructions of the disassembler */
    { "vfneg.v", "vfsgnjn.vv" }, { "vfabs.v", "vfsgnjx.vv" }, { "vneg.v", "vrsub.vx" }, { "vnot.v", "vxor.vi" },
    { "vncvt.x.x.w", "vnsrl.wx" }, { NULL, NULL } };
  g_autofree char *text = qemu_plugin_insn_disas(insn);
  char name[64];
  int i;

  text[strcspn(text, " \t")] = 0;
  snprintf(name, sizeof name, "%s", text);
  if (in->group == VARITH) {
    for (i = 0; alias[i][0]; i++) if (!strcmp(name, alias[i][0])) snprintf(name, sizeof name, "%s", alias[i][1]);
  } else {
    classify_vector_memory(in, name, sizeof name);
  }
  if (in->fixed < 0) in->row = row_of(name);
  if (in->row && g_str_has_prefix(name, "vmv") && g_str_has_suffix(name, "r.v")) in->fixed = in->row->cost[0][3];
  in->mnemonic = g_strdup(name);
}

static int is_scalar_memory(uint32_t code, size_t length)
{
  uint32_t op = code & 0x7f, quadrant = code & 3, f = (code >> 13) & 7;
  if (length == 4) return op == 0x03 || op == 0x23 || op == 0x07 || op == 0x27 || op == 0x2f;
  return (quadrant == 0 && f != 0) || (quadrant == 2 && f != 0 && f != 4);
}

static double scalar_cost(uint32_t code, size_t length)
{
  uint32_t op = code & 0x7f, f3 = (code >> 12) & 7, f7 = code >> 25;
  if (length != 4) return cost_alu;
  if ((op == 0x33 || op == 0x3b) && f7 == 1 && f3 >= 4) return cost_division;                 /* div, rem */
  if (op == 0x53 && (f7 >> 2 == 3 || f7 >> 2 == 11)) return cost_division;                    /* fdiv, fsqrt */
  if (op == 0x53 || op == 0x43 || op == 0x47 || op == 0x4b || op == 0x4f) return cost_fp;
  if (op == 0x63 || op == 0x67 || op == 0x6f) return cost_branch;
  return cost_alu;
}

static void translate(struct qemu_plugin_tb *tb, void *data)
{
  size_t n = qemu_plugin_tb_n_insns(tb), i;

  for (i = 0; i < n; i++) {
    struct qemu_plugin_insn *insn = qemu_plugin_tb_get_insn(tb, i);
    size_t length = qemu_plugin_insn_size(insn);
    Insn *in = g_new0(Insn, 1);
    uint32_t op, f3;
    int memory;

    in->eew = -1;
    in->fixed = -1;
    qemu_plugin_insn_data(insn, &in->code, sizeof in->code);
    if (max_symbols) in->symbol = symbol_of(insn);
    op = length == 4 ? in->code & 0x7f : 0;
    f3 = (in->code >> 12) & 7;
    if (op == 0x57 && f3 == 7) {
      in->group = VSET;
      qemu_plugin_register_vcpu_insn_exec_cb(insn, exec_vset, QEMU_PLUGIN_CB_R_REGS, in);
      continue;
    }
    memory = (op == 0x07 || op == 0x27) && (f3 == 0 || f3 >= 5);
    if (op == 0x57 || memory) {
      in->group = op == 0x57 ? VARITH : op == 0x07 ? VLOAD : VSTORE;
      classify_vector(in, insn);
      qemu_plugin_register_vcpu_insn_exec_cb(insn, exec_vector, QEMU_PLUGIN_CB_NO_REGS, in);
    } else {
      memory = is_scalar_memory(in->code, length);
      in->group = memory ? SMEM : SALU;
      in->fixed = memory ? cost_memory : scalar_cost(in->code, length);
      qemu_plugin_register_vcpu_insn_exec_cb(insn, exec_scalar, QEMU_PLUGIN_CB_NO_REGS, in);
    }
    if (memory && l1.way) qemu_plugin_register_vcpu_mem_cb(insn, memory_access, QEMU_PLUGIN_CB_NO_REGS, QEMU_PLUGIN_MEM_RW, in);
  }
}

/* ---- start and end ---- */

static gint most_expensive_first(gconstpointer a, gconstpointer b)
{
  double x = (*(Symbol *const *) a)->cycles, y = (*(Symbol *const *) b)->cycles;
  return x < y ? 1 : x > y ? -1 : 0;
}

static void print_groups(GString *s, const char *title, const double *v)
{
  double sum = 0;
  int i;
  for (i = 0; i < GROUPS; i++) sum += v[i];
  g_string_append_printf(s, "%s serial=%.0f", title, sum);
  for (i = 0; i < GROUPS; i++) g_string_append_printf(s, " %s=%.0f", group_name[i], v[i]);
  g_string_append_c(s, '\n');
}

static void at_exit(void *data)
{
  g_autoptr(GString) s = g_string_new("");
  uint64_t total = 0;
  int i;

  for (i = 0; i < GROUPS; i++) total += insns[i];
  g_string_append_printf(s, "insns total=%" PRIu64, total);
  for (i = 0; i < GROUPS; i++) g_string_append_printf(s, " %s=%" PRIu64, group_name[i], insns[i]);
  g_string_append_c(s, '\n');
  print_groups(s, "cycles", cycles);
  g_string_append_printf(s, "mem l1acc=%" PRIu64 " l1miss=%" PRIu64 " l2miss=%" PRIu64 " l2wb=%" PRIu64 " tlbmiss=%" PRIu64 " dram=%" PRIu64 " misaligned=%" PRIu64 "\n",
                         l1_accesses, l1_misses, l2_misses, l2_writebacks, tlb_misses, (l2_misses + l2_writebacks) * 64, misaligned);
  if (max_symbols) {
    g_autoptr(GPtrArray) all = g_ptr_array_new();
    GHashTableIter it;
    gpointer key, value;
    g_hash_table_iter_init(&it, symbols);
    while (g_hash_table_iter_next(&it, &key, &value)) g_ptr_array_add(all, value);
    g_ptr_array_sort(all, most_expensive_first);
    for (i = 0; i < (int) all->len && i < max_symbols; i++) {
      Symbol *y = all->pdata[i];
      g_string_append_printf(s, "sym %.0f insns=%" PRIu64 " l1miss=%" PRIu64 " l2miss=%" PRIu64 " vload=%.0f vstore=%.0f varith=%.0f scalar=%.0f %.150s\n",
                             y->cycles, y->insns, y->l1_misses, y->l2_misses, y->group[VLOAD], y->group[VSTORE], y->group[VARITH],
                             y->group[SALU] + y->group[SMEM] + y->group[VSET], y->name);
    }
  }
  qemu_plugin_outs(s->str);
}

static void vcpu_init(unsigned int cpu, void *data)
{
  static const char *const abi[32] = {
    "zero", "ra", "sp", "gp", "tp", "t0", "t1", "t2", "s0", "s1", "a0", "a1", "a2", "a3", "a4", "a5",
    "a6", "a7", "s2", "s3", "s4", "s5", "s6", "s7", "s8", "s9", "s10", "s11", "t3", "t4", "t5", "t6" };
  g_autoptr(GArray) all = qemu_plugin_get_registers();
  int found = 0, r;
  guint i;

  for (i = 0; i < all->len; i++) {
    qemu_plugin_reg_descriptor *d = &g_array_index(all, qemu_plugin_reg_descriptor, i);
    for (r = 0; r < 32; r++) {
      char x[8];
      snprintf(x, sizeof x, "x%d", r);
      if (!x_register[r] && (!strcmp(d->name, abi[r]) || !strcmp(d->name, x) || (r == 8 && !strcmp(d->name, "fp")))) {
        x_register[r] = d->handle;
        found++;
      }
    }
  }
  if (found != 32) qemu_plugin_outs("rvvcost: integer registers not found, vl is unknown\n");
}

static int read_table(const char *path)
{
  FILE *f = path ? fopen(path, "r") : NULL;
  char line[4096];

  if (!f) return 0;
  while (fgets(line, sizeof line, f)) {
    g_auto(GStrv) t = NULL;
    Row *r;
    int width, l;
    if (line[0] == '#' || g_str_has_prefix(line, "mnemonic")) continue;
    line[strcspn(line, "\n")] = 0;
    t = g_strsplit(line, "\t", 0);
    if (g_strv_length(t) != 1 + 4 * 7) continue;
    r = g_new(Row, 1);
    for (width = 0; width < 4; width++) for (l = 0; l < 7; l++) {
      const char *v = t[1 + width * 7 + l];
      const char *slash = strchr(v, '/');
      r->cost[width][l] = v[0] == '-' ? -1.0f : (float) atof(v);
      r->one[width][l] = slash ? (float) atof(slash + 1) : r->cost[width][l];
    }
    g_hash_table_insert(rows, g_strdup(t[0]), r);
  }
  fclose(f);
  return 1;
}

QEMU_PLUGIN_EXPORT int qemu_plugin_install(qemu_plugin_id_t id, const qemu_info_t *info, int argc, char **argv)
{
  long l1_kb = 32, l2_kb = 512;
  int l1_ways = 8, l2_ways = 16, i;
  const char *table = NULL;

  rows = g_hash_table_new(g_str_hash, g_str_equal);
  symbols = g_hash_table_new(g_str_hash, g_str_equal);
  warnings = g_hash_table_new(g_str_hash, g_str_equal);
  register_bytes = g_byte_array_new();
  for (i = 0; i < argc; i++) {
    const char *v = strchr(argv[i], '=');
    int ok = v != NULL;
    if (ok) v++;
    if (!ok) ;
    else if (g_str_has_prefix(argv[i], "table=")) table = v;
    else if (g_str_has_prefix(argv[i], "vlen=")) vlen = atoi(v);
    else if (g_str_has_prefix(argv[i], "syms=")) max_symbols = atoi(v);
    else if (g_str_has_prefix(argv[i], "l1=")) ok = sscanf(v, "%ld:%d", &l1_kb, &l1_ways) == 2;
    else if (g_str_has_prefix(argv[i], "l2=")) ok = sscanf(v, "%ld:%d", &l2_kb, &l2_ways) == 2;
    else if (g_str_has_prefix(argv[i], "scalar=")) ok = sscanf(v, "%lf:%lf:%lf:%lf", &cost_alu, &cost_memory, &cost_fp, &cost_branch) == 4;
    else ok = 0;
    if (!ok) { fprintf(stderr, "rvvcost: bad argument %s\n", argv[i]); return -1; }
  }
  if (!read_table(table)) { fprintf(stderr, "rvvcost: table=<file> is needed\n"); return -1; }
  cache_init(&l1, l1_kb, l1_ways);
  cache_init(&l2, l2_kb, l2_ways);
  qemu_plugin_register_vcpu_init_cb(id, vcpu_init, NULL);
  qemu_plugin_register_vcpu_tb_trans_cb(id, translate, NULL);
  qemu_plugin_register_atexit_cb(id, at_exit, NULL);
  return 0;
}
