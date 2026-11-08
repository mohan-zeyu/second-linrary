/*
 * rvvclass: QEMU TCG plugin that classifies every executed RISC-V instruction.
 *
 *   qemu-riscv64 -plugin build/plugins/librvvclass.so -d plugin -D out.txt ./prog
 *
 * Output (one line): total=<n> scalar=<n> vsetvl=<n> vload=<n> vstore=<n> vgather=<n> valu=<n>
 *   vsetvl  vsetvli / vsetivli / vsetvl              (OP-V, funct3 = 111)
 *   vload   vector loads incl. segment / whole-reg   (LOAD-FP, width field 0/5/6/7)
 *   vstore  vector stores                            (STORE-FP, width field 0/5/6/7)
 *   vgather vrgather.vv/.vx/.vi, vrgatherei16        (OP-V, funct6 001100 / 001110 with OPIV*)
 *   valu    every other OP-V instruction
 *   scalar  everything else (including compressed instructions)
 * Counts are exact dynamic counts (inline per-vCPU adds), single-threaded programs.
 */
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <glib.h>
#include <qemu-plugin.h>

QEMU_PLUGIN_EXPORT int qemu_plugin_version = QEMU_PLUGIN_VERSION;

enum { C_SCALAR, C_VSETVL, C_VLOAD, C_VSTORE, C_VGATHER, C_VALU, C_N };
static const char *names[C_N] = { "scalar", "vsetvl", "vload", "vstore", "vgather", "valu" };
typedef struct { uint64_t c[C_N]; } Counts;
static struct qemu_plugin_scoreboard *sb;
static qemu_plugin_u64 cnt[C_N];

static int classify(uint32_t insn, size_t len)
{
  if (len != 4) return C_SCALAR;
  uint32_t opc = insn & 0x7f, f3 = (insn >> 12) & 7, f6 = insn >> 26;
  if (opc == 0x57) {
    if (f3 == 7) return C_VSETVL;
    if ((f3 == 0 || f3 == 3 || f3 == 4) && f6 == 0x0c) return C_VGATHER;   /* vrgather.vv/vi/vx */
    if (f3 == 0 && f6 == 0x0e) return C_VGATHER;                           /* vrgatherei16.vv */
    return C_VALU;
  }
  if (opc == 0x07 && (f3 == 0 || f3 >= 5)) return C_VLOAD;
  if (opc == 0x27 && (f3 == 0 || f3 >= 5)) return C_VSTORE;
  return C_SCALAR;
}

static void tb_trans(struct qemu_plugin_tb *tb, void *udata)
{
  size_t n = qemu_plugin_tb_n_insns(tb);
  for (size_t i = 0; i < n; i++) {
    struct qemu_plugin_insn *insn = qemu_plugin_tb_get_insn(tb, i);
    uint32_t raw = 0;
    size_t len = qemu_plugin_insn_data(insn, &raw, sizeof raw);
    int c = classify(raw, qemu_plugin_insn_size(insn));
    (void) len;
    qemu_plugin_register_vcpu_insn_exec_inline_per_vcpu(insn, QEMU_PLUGIN_INLINE_ADD_U64, cnt[c], 1);
  }
}

static void at_exit(void *udata)
{
  uint64_t v[C_N], total = 0;
  for (int i = 0; i < C_N; i++) { v[i] = qemu_plugin_u64_sum(cnt[i]); total += v[i]; }
  g_autoptr(GString) s = g_string_new("");
  g_string_append_printf(s, "total=%" PRIu64, total);
  for (int i = 0; i < C_N; i++) g_string_append_printf(s, " %s=%" PRIu64, names[i], v[i]);
  g_string_append(s, "\n");
  qemu_plugin_outs(s->str);
  qemu_plugin_scoreboard_free(sb);
}

QEMU_PLUGIN_EXPORT int qemu_plugin_install(qemu_plugin_id_t id, const qemu_info_t *info, int argc, char **argv)
{
  sb = qemu_plugin_scoreboard_new(sizeof(Counts));
  for (int i = 0; i < C_N; i++)
    cnt[i] = qemu_plugin_scoreboard_u64_in_struct(sb, Counts, c[i]);
  qemu_plugin_register_vcpu_tb_trans_cb(id, tb_trans, NULL);
  qemu_plugin_register_atexit_cb(id, at_exit, NULL);
  return 0;
}
