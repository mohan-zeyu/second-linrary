/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the pocketfft-rvv and gf-complete-rvv authors
 *
 * rvvcost: QEMU plugin that estimates where the cycles of an RVV program go on a real core.
 *
 *   qemu-riscv64 -plugin librvvcost.so,table=costs/x60.tsv,vlen=256,l1=32:4,l2=512:16 \
 *                -d plugin -D out ./program
 *
 * An instruction count charges 1 for vle64.v, vlseg2e64.v and vrgather.vv at LMUL 4 alike.  This
 * plugin charges every executed vector instruction the reciprocal throughput that was measured on
 * the core for its mnemonic, element width and register group (costs/<core>.tsv, made by
 * make_costs.py).  The table has two measurements, with full vectors and with one element.  In
 * between the plugin interpolates: by the number of registers that vl reaches or, for segment,
 * strided and indexed accesses, by the number of elements.  It also simulates the data caches on
 * the real addresses: L1 and L2 with LRU, write-back, write-allocate, 64-byte lines, and a TLB of
 * 64 entries for pages of 4 KiB.
 *
 * Options
 *   table=<file>       the costs of the core; the only one that is required
 *   vlen=<bits>        128
 *   l1=, l2=           size in KiB and ways, 32:8 and 512:16
 *   scalar=            costs of integer, memory, floating-point and branch instructions, 0.5:1:1:1
 *   syms=<n>           also print the n most expensive functions
 *   marks=1            also print the numbers so far whenever the program calls lseek(-7, 0, 0)
 *
 * Output
 *   mark, exit         the numbers that follow are those up to a mark, up to the end
 *   insns              executed instructions: total, and by group: salu, smem (scalar memory),
 *                      vset, vload, vstore, varith
 *   cycles             the cost of each group; serial is their sum
 *   mem                cache lines touched, L1 misses, L2 misses, dirty lines evicted from L2, TLB
 *                      misses, bytes from and to DRAM, misaligned vector elements
 *   sym                one line for each function (syms=)
 *
 * Not modelled: latencies, dependencies, overlap of the units, prefetching, and the time that a
 * cache miss takes.  The costs of scalar instructions are assumptions.  Use the numbers for the
 * ratio between two versions of a program, never as a prediction of time.  Programs with one
 * thread only: there is one vector length and one set of caches.
 */
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <glib.h>
#include <qemu-plugin.h>

QEMU_PLUGIN_EXPORT int qemu_plugin_version = QEMU_PLUGIN_VERSION;

enum { SALU, SMEM, VSET, VLOAD, VSTORE, VARITH, GROUPS };
static const char *const group_name[GROUPS] = {"salu", "smem", "vset", "vload", "vstore", "varith"};

enum { WIDTHS = 4, LMULS = 7 }; /* e8 e16 e32 e64; mf8 mf4 mf2 m1 m2 m4 m8 */
enum { M1 = 3 };                /* the column of LMUL 1 */

/* Costs of one mnemonic with full vectors and with one element; negative: not measured. */
typedef struct {
  float full[WIDTHS][LMULS];
  float one[WIDTHS][LMULS];
} Row;

typedef struct {
  char *name;
  uint64_t insns, l1_misses, l2_misses;
  double cycles, group[GROUPS];
} Symbol;

/* What is known about an instruction of the program when it is translated. */
typedef struct {
  char *mnemonic;
  const Row *row;
  float fixed; /* cost that does not depend on vtype, or -1 */
  int group;
  int eew;         /* log2(bytes) of the width in the instruction, or -1: it is SEW */
  int per_element; /* segment, strided, indexed: vl counts in elements, not in registers */
  int warned;
  uint32_t code;
  Symbol *symbol;
} Insn;

/* Set by the options. */
static int vlen = 128, max_symbols;
static double cost_integer = 0.5, cost_memory = 1, cost_fp = 1, cost_branch = 1;
static const double cost_division = 12;

static GHashTable *rows, *symbols, *warnings;
static uint64_t insns[GROUPS];
static double cycles[GROUPS];

/* ---- vector state, followed at every vsetvli and vsetivli ---- */

static int sew, lmul = M1; /* log2(element bytes); column of Row */
static uint64_t vl;
static struct qemu_plugin_register *x_register[32];
static GByteArray *register_bytes;

static uint64_t read_x(int r)
{
  uint64_t value = 0;

  g_byte_array_set_size(register_bytes, 0);
  if (x_register[r] && qemu_plugin_read_register(x_register[r], register_bytes) &&
      register_bytes->len >= sizeof value)
    memcpy(&value, register_bytes->data, sizeof value);
  return value;
}

static void charge(Insn *in, double cost)
{
  insns[in->group]++;
  cycles[in->group] += cost;
  if (in->symbol) {
    in->symbol->insns++;
    in->symbol->cycles += cost;
    in->symbol->group[in->group] += cost;
  }
}

static void exec_vset(unsigned int cpu, void *data)
{
  enum { VSETVL = 2, VSETIVLI = 3 }; /* bits 31 and 30; vsetvli: 0 or 1 */
  Insn *in = data;
  int form = in->code >> 30, rd = (in->code >> 7) & 31, rs1 = (in->code >> 15) & 31;
  uint32_t vtype = (in->code >> 20) & (form == VSETIVLI ? 0x3ff : 0x7ff);
  int vlmul = vtype & 7;
  uint64_t vlmax, avl;

  charge(in, cost_integer);
  if (form == VSETVL)
    return; /* vtype comes from a register: only used to restore a context */
  sew = (vtype >> 3) & 7;
  lmul = vlmul < 4 ? M1 + vlmul : vlmul - 5;
  vlmax = (uint64_t) vlen >> (3 + sew);
  vlmax = lmul >= M1 ? vlmax << (lmul - M1) : vlmax >> (M1 - lmul);
  if (form == VSETIVLI)
    avl = rs1;
  else if (rs1 != 0)
    avl = read_x(rs1);
  else if (rd != 0)
    avl = vlmax;
  else
    return; /* vsetvli x0, x0: vl stays */
  vl = avl < vlmax ? avl : vlmax;
}

static void warn_no_cost(Insn *in, int width, int column)
{
  char *text;

  if (in->warned)
    return;
  in->warned = 1;
  text = g_strdup_printf("no cost for %s e%d column %d\n", in->mnemonic, 8 << width, column);
  if (g_hash_table_add(warnings, text))
    qemu_plugin_outs(text);
}

static void exec_vector(unsigned int cpu, void *data)
{
  Insn *in = data;
  double full, reached = vl < 1 ? 1 : (double) vl; /* in registers or elements */
  int width = sew, column = lmul;
  float cost, one;

  if (in->fixed >= 0) {
    charge(in, in->fixed);
    return;
  }
  if (in->eew >= 0) {
    column += in->eew - sew;
    width = in->eew;
  }
  column = CLAMP(column, 0, LMULS - 1);
  width &= WIDTHS - 1;
  cost = in->row ? in->row->full[width][column] : -1;
  one = in->row ? in->row->one[width][column] : -1;
  if (cost < 0) { /* one cycle per register, and a warning */
    cost = one = column > M1 ? 1 << (column - M1) : 1;
    warn_no_cost(in, width, column);
  }
  full = (double) (vlen >> (3 + width)) *
         (column >= M1 ? 1 << (column - M1) : 1.0 / (1 << (M1 - column)));
  if (!in->per_element && column > M1) {
    reached = ceil(reached / (vlen >> (3 + width)));
    full = 1 << (column - M1);
  }
  charge(in, reached >= full ? cost : one + (cost - one) * (reached - 1) / (full - 1));
}

static void exec_scalar(unsigned int cpu, void *data)
{
  Insn *in = data;

  charge(in, in->fixed);
}

/* ---- caches ---- */

enum { LINE_BYTES = 64, PAGE_SHIFT = 12, TLB_ENTRIES = 64 };
static const uint64_t NOTHING = ~0ull;

typedef struct {
  uint64_t line, used;
  uint8_t dirty, valid;
} Way;

typedef struct {
  int sets, ways;
  Way *way;
} Cache;

static Cache l1, l2;
static uint64_t clock_ticks; /* for "least recently used" */
static uint64_t l1_accesses, l1_misses, l2_misses, l2_writebacks, tlb_misses;
static uint64_t misaligned; /* elements at addresses that are no multiple of their size */
static uint64_t tlb_page[TLB_ENTRIES], tlb_used[TLB_ENTRIES];
static uint64_t last_page = ~0ull, last_line = ~0ull;
static int last_store;

static void cache_init(Cache *c, long kilobytes, int ways)
{
  c->ways = ways;
  c->sets = (int) (kilobytes * 1024 / LINE_BYTES / ways);
  c->way = g_new0(Way, (size_t) c->sets * ways);
}

/* 1: hit.  0: miss; the line is filled in, and a dirty line that had to go is put into *evicted. */
static int cache_access(Cache *c, uint64_t line, int store, uint64_t *evicted)
{
  Way *set = c->way + (line % c->sets) * c->ways;
  int victim = 0, i;

  *evicted = NOTHING;
  for (i = 0; i < c->ways; i++) {
    if (set[i].valid && set[i].line == line) {
      set[i].used = ++clock_ticks;
      set[i].dirty |= store;
      return 1;
    }
    if (!set[i].valid)
      victim = i;
    else if (set[victim].valid && set[i].used < set[victim].used)
      victim = i;
  }
  if (set[victim].valid && set[victim].dirty)
    *evicted = set[victim].line;
  set[victim] = (Way){line, ++clock_ticks, (uint8_t) store, 1};
  return 0;
}

static void tlb_access(uint64_t page)
{
  int victim = 0, i;

  if (page == last_page)
    return;
  last_page = page;
  for (i = 0; i < TLB_ENTRIES; i++) {
    if (tlb_page[i] == page + 1) { /* 0: an empty entry */
      tlb_used[i] = ++clock_ticks;
      return;
    }
    if (tlb_used[i] < tlb_used[victim])
      victim = i;
  }
  tlb_misses++;
  tlb_page[victim] = page + 1;
  tlb_used[victim] = ++clock_ticks;
}

static void memory_access(unsigned int cpu, qemu_plugin_meminfo_t info, uint64_t address,
                          void *data)
{
  Insn *in = data;
  uint64_t line = address / LINE_BYTES, evicted, evicted2;
  uint64_t size = 1ull << qemu_plugin_mem_size_shift(info);
  int store = qemu_plugin_mem_is_store(info);

  if ((in->group == VLOAD || in->group == VSTORE) && address % size != 0)
    misaligned++;
  if (line == last_line && (last_store || !store))
    return;
  last_line = line;
  last_store = store;
  l1_accesses++;
  tlb_access(address >> PAGE_SHIFT);
  if (cache_access(&l1, line, store, &evicted))
    return;
  l1_misses++;
  if (in->symbol)
    in->symbol->l1_misses++;
  if (evicted != NOTHING) {
    cache_access(&l2, evicted, 1, &evicted2);
    if (evicted2 != NOTHING)
      l2_writebacks++;
  }
  if (!cache_access(&l2, line, 0, &evicted2)) {
    l2_misses++;
    if (in->symbol)
      in->symbol->l2_misses++;
  }
  if (evicted2 != NOTHING)
    l2_writebacks++;
}

/* ---- translation: classify each instruction once ---- */

enum { /* major opcodes, bits 6 to 0 */
       OP_LOAD = 0x03,
       OP_LOAD_FP = 0x07, /* also the vector loads */
       OP_STORE = 0x23,
       OP_STORE_FP = 0x27, /* also the vector stores */
       OP_AMO = 0x2f,
       OP_INTEGER = 0x33,
       OP_INTEGER_32 = 0x3b,
       OP_FMADD = 0x43,
       OP_FMSUB = 0x47,
       OP_FNMSUB = 0x4b,
       OP_FNMADD = 0x4f,
       OP_FP = 0x53,
       OP_VECTOR = 0x57,
       OP_BRANCH = 0x63,
       OP_JALR = 0x67,
       OP_JAL = 0x6f
};

static Symbol *symbol_of(struct qemu_plugin_insn *insn)
{
  const char *name = qemu_plugin_insn_symbol(insn);
  Symbol *s;

  if (!name)
    name = "?";
  s = g_hash_table_lookup(symbols, name);
  if (!s) {
    s = g_new0(Symbol, 1);
    s->name = g_strdup(name);
    g_hash_table_insert(symbols, s->name, s);
  }
  return s;
}

static const Row *row_of(const char *mnemonic)
{
  return g_hash_table_lookup(rows, mnemonic);
}

/* The name under which the table has a load or store, and what vl means for it. */
static void classify_vector_memory(Insn *in, char *name, size_t size)
{
  enum { UNIT_STRIDE = 0, INDEXED_UNORDERED = 1, INDEXED_ORDERED = 3 };
  enum { WHOLE_REGISTERS = 8, MASK = 11 }; /* field lumop or sumop of unit-stride accesses */
  static const int width_of[8] = {0, 0, 0, 0, 0, 1, 2, 3};
  static const int column_of[9] = {0, M1, M1 + 1, 0, M1 + 2, 0, 0, 0, M1 + 3}; /* registers */
  uint32_t code = in->code;
  int width = width_of[(code >> 12) & 7], mode = (code >> 26) & 3;
  int fields = (code >> 29) + 1, unit = (code >> 20) & 31;
  char way = in->group == VLOAD ? 'l' : 's';

  in->per_element = mode != UNIT_STRIDE || fields > 1;
  if (mode == UNIT_STRIDE && (unit == WHOLE_REGISTERS || unit == MASK)) {
    /* vl1r.v, vs8r.v, vlm.v ...: like the unit-stride access of a group of that size */
    int column = unit == MASK ? M1 : column_of[fields];
    snprintf(name, size, "v%ce8.v", way);
    in->fixed = row_of(name) ? row_of(name)->full[0][column] : unit == MASK ? 1 : fields;
    return;
  }
  /* rvv-bench has no indexed accesses: they are charged like strided ones, a lower bound */
  if (mode == INDEXED_UNORDERED || mode == INDEXED_ORDERED)
    width = 3;
  in->eew = width;
  if (fields > 1)
    snprintf(name, size, "v%c%sseg%de%d.v", way, mode ? "s" : "", fields, 8 << width);
  else
    snprintf(name, size, "v%c%se%d.v", way, mode ? "s" : "", 8 << width);
}

static void classify_vector(Insn *in, struct qemu_plugin_insn *insn)
{
  static const char *const alias[][2] = {/* pseudo-instructions of the disassembler */
                                         {"vfneg.v", "vfsgnjn.vv"},
                                         {"vfabs.v", "vfsgnjx.vv"},
                                         {"vneg.v", "vrsub.vx"},
                                         {"vnot.v", "vxor.vi"},
                                         {"vncvt.x.x.w", "vnsrl.wx"}};
  g_autofree char *text = qemu_plugin_insn_disas(insn);
  char name[64];
  size_t i;

  text[strcspn(text, " \t")] = 0;
  snprintf(name, sizeof name, "%s", text);
  if (in->group == VARITH) {
    for (i = 0; i < G_N_ELEMENTS(alias); i++)
      if (!strcmp(name, alias[i][0]))
        snprintf(name, sizeof name, "%s", alias[i][1]);
  } else {
    classify_vector_memory(in, name, sizeof name);
  }
  if (in->fixed < 0)
    in->row = row_of(name);
  if (in->row && g_str_has_prefix(name, "vmv") && g_str_has_suffix(name, "r.v"))
    in->fixed = in->row->full[0][M1]; /* vmv2r.v ...: does not depend on vtype */
  in->mnemonic = g_strdup(name);
}

static int is_scalar_memory(uint32_t code, size_t length)
{
  uint32_t op = code & 0x7f, quadrant = code & 3, funct = (code >> 13) & 7;

  if (length == 4)
    return op == OP_LOAD || op == OP_STORE || op == OP_LOAD_FP || op == OP_STORE_FP || op == OP_AMO;
  return (quadrant == 0 && funct != 0) || (quadrant == 2 && funct != 0 && funct != 4);
}

static double scalar_cost(uint32_t code, size_t length)
{
  uint32_t op = code & 0x7f, funct3 = (code >> 12) & 7, funct7 = code >> 25;

  if (length != 4)
    return cost_integer;
  switch (op) {
    case OP_INTEGER:
    case OP_INTEGER_32:
      return funct7 == 1 && funct3 >= 4 ? cost_division : cost_integer; /* div, rem */
    case OP_FP:
      return funct7 >> 2 == 3 || funct7 >> 2 == 11 ? cost_division : cost_fp; /* fdiv, fsqrt */
    case OP_FMADD:
    case OP_FMSUB:
    case OP_FNMSUB:
    case OP_FNMADD:
      return cost_fp;
    case OP_BRANCH:
    case OP_JALR:
    case OP_JAL:
      return cost_branch;
    default:
      return cost_integer;
  }
}

static void translate_instruction(struct qemu_plugin_insn *insn)
{
  size_t length = qemu_plugin_insn_size(insn);
  Insn *in = g_new0(Insn, 1);
  uint32_t op, width;
  int memory;

  in->eew = -1;
  in->fixed = -1;
  qemu_plugin_insn_data(insn, &in->code, sizeof in->code);
  if (max_symbols)
    in->symbol = symbol_of(insn);
  op = length == 4 ? in->code & 0x7f : 0;
  width = (in->code >> 12) & 7;
  if (op == OP_VECTOR && width == 7) {
    in->group = VSET;
    qemu_plugin_register_vcpu_insn_exec_cb(insn, exec_vset, QEMU_PLUGIN_CB_R_REGS, in);
    return;
  }
  memory = (op == OP_LOAD_FP || op == OP_STORE_FP) && (width == 0 || width >= 5);
  if (op == OP_VECTOR || memory) {
    in->group = op == OP_VECTOR ? VARITH : op == OP_LOAD_FP ? VLOAD : VSTORE;
    classify_vector(in, insn);
    qemu_plugin_register_vcpu_insn_exec_cb(insn, exec_vector, QEMU_PLUGIN_CB_NO_REGS, in);
  } else {
    memory = is_scalar_memory(in->code, length);
    in->group = memory ? SMEM : SALU;
    in->fixed = memory ? cost_memory : scalar_cost(in->code, length);
    qemu_plugin_register_vcpu_insn_exec_cb(insn, exec_scalar, QEMU_PLUGIN_CB_NO_REGS, in);
  }
  if (memory && l1.way)
    qemu_plugin_register_vcpu_mem_cb(insn, memory_access, QEMU_PLUGIN_CB_NO_REGS,
                                     QEMU_PLUGIN_MEM_RW, in);
}

static void translate(struct qemu_plugin_tb *block, void *data)
{
  size_t n = qemu_plugin_tb_n_insns(block), i;

  for (i = 0; i < n; i++)
    translate_instruction(qemu_plugin_tb_get_insn(block, i));
}

/* ---- output ---- */

static gint most_expensive_first(gconstpointer a, gconstpointer b)
{
  double x = (*(Symbol *const *) a)->cycles, y = (*(Symbol *const *) b)->cycles;

  return x < y ? 1 : x > y ? -1 : 0;
}

static void print_totals(GString *s)
{
  uint64_t instructions = 0;
  double serial = 0;
  int i;

  for (i = 0; i < GROUPS; i++) {
    instructions += insns[i];
    serial += cycles[i];
  }
  g_string_append_printf(s, "insns total=%" PRIu64, instructions);
  for (i = 0; i < GROUPS; i++)
    g_string_append_printf(s, " %s=%" PRIu64, group_name[i], insns[i]);
  g_string_append_printf(s, "\ncycles serial=%.0f", serial);
  for (i = 0; i < GROUPS; i++)
    g_string_append_printf(s, " %s=%.0f", group_name[i], cycles[i]);
  g_string_append_printf(s, "\nmem l1acc=%" PRIu64 " l1miss=%" PRIu64 " l2miss=%" PRIu64,
                         l1_accesses, l1_misses, l2_misses);
  g_string_append_printf(s, " l2wb=%" PRIu64 " tlbmiss=%" PRIu64 " dram=%" PRIu64, l2_writebacks,
                         tlb_misses, (l2_misses + l2_writebacks) * LINE_BYTES);
  g_string_append_printf(s, " misaligned=%" PRIu64 "\n", misaligned);
}

static void print_symbols(GString *s)
{
  g_autoptr(GPtrArray) all = g_ptr_array_new();
  GHashTableIter it;
  gpointer key, value;
  guint i;

  g_hash_table_iter_init(&it, symbols);
  while (g_hash_table_iter_next(&it, &key, &value))
    g_ptr_array_add(all, value);
  g_ptr_array_sort(all, most_expensive_first);
  for (i = 0; i < all->len && i < (guint) max_symbols; i++) {
    const Symbol *y = all->pdata[i];
    g_string_append_printf(s, "sym %.0f insns=%" PRIu64 " l1miss=%" PRIu64 " l2miss=%" PRIu64,
                           y->cycles, y->insns, y->l1_misses, y->l2_misses);
    g_string_append_printf(s, " vload=%.0f vstore=%.0f varith=%.0f scalar=%.0f %.150s\n",
                           y->group[VLOAD], y->group[VSTORE], y->group[VARITH],
                           y->group[SALU] + y->group[SMEM] + y->group[VSET], y->name);
  }
}

static void on_syscall(unsigned int cpu, int64_t number, uint64_t a1, uint64_t a2, uint64_t a3,
                       uint64_t a4, uint64_t a5, uint64_t a6, uint64_t a7, uint64_t a8, void *data)
{
  enum { LSEEK = 62, MARK = -7 }; /* a file descriptor that cannot exist, so nothing happens */

  if (number == LSEEK && (int32_t) a1 == MARK) {
    g_autoptr(GString) s = g_string_new("mark\n");
    print_totals(s);
    qemu_plugin_outs(s->str);
  }
}

static void at_exit(void *data)
{
  g_autoptr(GString) s = g_string_new("exit\n");

  print_totals(s);
  if (max_symbols)
    print_symbols(s);
  qemu_plugin_outs(s->str);
}

/* ---- start ---- */

/* The integer registers are needed for the vector length that vsetvli asks for. */
static void vcpu_init(unsigned int cpu, void *data)
{
  static const char *const abi[32] = {"zero", "ra", "sp",  "gp",  "tp", "t0", "t1", "t2",
                                      "s0",   "s1", "a0",  "a1",  "a2", "a3", "a4", "a5",
                                      "a6",   "a7", "s2",  "s3",  "s4", "s5", "s6", "s7",
                                      "s8",   "s9", "s10", "s11", "t3", "t4", "t5", "t6"};
  g_autoptr(GArray) all = qemu_plugin_get_registers();
  int found = 0, r;
  guint i;

  for (i = 0; i < all->len; i++) {
    qemu_plugin_reg_descriptor *d = &g_array_index(all, qemu_plugin_reg_descriptor, i);
    for (r = 0; r < 32; r++) {
      char x[8];
      snprintf(x, sizeof x, "x%d", r);
      if (!x_register[r] &&
          (!strcmp(d->name, abi[r]) || !strcmp(d->name, x) || (r == 8 && !strcmp(d->name, "fp")))) {
        x_register[r] = d->handle;
        found++;
      }
    }
  }
  if (found != 32)
    qemu_plugin_outs("rvvcost: integer registers not found, vl is unknown\n");
}

/* A line of the table: mnemonic, then "full/one", "both" or "-" for each width and LMUL. */
static void read_row(char *line)
{
  g_auto(GStrv) cell = NULL;
  Row *row;
  int width, column;

  line[strcspn(line, "\n")] = 0;
  cell = g_strsplit(line, "\t", 0);
  if (g_strv_length(cell) != 1 + WIDTHS * LMULS)
    return;
  row = g_new(Row, 1);
  for (width = 0; width < WIDTHS; width++) {
    for (column = 0; column < LMULS; column++) {
      const char *value = cell[1 + width * LMULS + column];
      const char *slash = strchr(value, '/');
      row->full[width][column] = value[0] == '-' ? -1.0f : (float) atof(value);
      row->one[width][column] = slash ? (float) atof(slash + 1) : row->full[width][column];
    }
  }
  g_hash_table_insert(rows, g_strdup(cell[0]), row);
}

static int read_table(const char *path)
{
  FILE *f = path ? fopen(path, "r") : NULL;
  char line[4096];

  if (!f)
    return 0;
  while (fgets(line, sizeof line, f))
    if (line[0] != '#' && !g_str_has_prefix(line, "mnemonic"))
      read_row(line);
  fclose(f);
  return 1;
}

typedef struct {
  const char *table;
  long l1_kilobytes, l2_kilobytes;
  int l1_ways, l2_ways, marks;
} Options;

static int read_option(const char *argument, Options *o)
{
  const char *value = strchr(argument, '=');

  if (!value)
    return 0;
  value++;
  if (g_str_has_prefix(argument, "table="))
    o->table = value;
  else if (g_str_has_prefix(argument, "vlen="))
    vlen = atoi(value);
  else if (g_str_has_prefix(argument, "syms="))
    max_symbols = atoi(value);
  else if (g_str_has_prefix(argument, "marks="))
    o->marks = atoi(value);
  else if (g_str_has_prefix(argument, "l1="))
    return sscanf(value, "%ld:%d", &o->l1_kilobytes, &o->l1_ways) == 2;
  else if (g_str_has_prefix(argument, "l2="))
    return sscanf(value, "%ld:%d", &o->l2_kilobytes, &o->l2_ways) == 2;
  else if (g_str_has_prefix(argument, "scalar="))
    return sscanf(value, "%lf:%lf:%lf:%lf", &cost_integer, &cost_memory, &cost_fp, &cost_branch) ==
           4;
  else
    return 0;
  return 1;
}

QEMU_PLUGIN_EXPORT int qemu_plugin_install(qemu_plugin_id_t id, const qemu_info_t *info, int argc,
                                           char **argv)
{
  Options o = {.l1_kilobytes = 32, .l1_ways = 8, .l2_kilobytes = 512, .l2_ways = 16};
  int i;

  rows = g_hash_table_new(g_str_hash, g_str_equal);
  symbols = g_hash_table_new(g_str_hash, g_str_equal);
  warnings = g_hash_table_new(g_str_hash, g_str_equal);
  register_bytes = g_byte_array_new();
  for (i = 0; i < argc; i++) {
    if (!read_option(argv[i], &o)) {
      fprintf(stderr, "rvvcost: bad argument %s\n", argv[i]);
      return -1;
    }
  }
  if (!read_table(o.table)) {
    fprintf(stderr, "rvvcost: cannot read the costs, table=<file> is needed\n");
    return -1;
  }
  cache_init(&l1, o.l1_kilobytes, o.l1_ways);
  cache_init(&l2, o.l2_kilobytes, o.l2_ways);
  qemu_plugin_register_vcpu_init_cb(id, vcpu_init, NULL);
  qemu_plugin_register_vcpu_tb_trans_cb(id, translate, NULL);
  if (o.marks)
    qemu_plugin_register_vcpu_syscall_cb(id, on_syscall, NULL);
  qemu_plugin_register_atexit_cb(id, at_exit, NULL);
  return 0;
}
