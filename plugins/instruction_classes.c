/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (C) 2026 the gf-complete-rvv authors
 *
 * instruction_classes: QEMU plugin that counts the executed instructions of a program.
 *
 *   qemu-riscv64 -plugin libinstruction_classes.so -d plugin -D out ./program
 *
 * Prints one line, "total=<n>".  For a RISC-V program the classes follow:
 *
 *   scalar    everything that is not listed below
 *   vsetvl    vsetvli, vsetivli, vsetvl
 *   vload     vector loads, also of segments and whole registers
 *   vstore    vector stores, likewise
 *   vgather   vrgather.vv, .vx, .vi and vrgatherei16.vv: the table look-ups
 *   valu      every other vector instruction
 */
#include <stdint.h>

#include <glib.h>
#include <qemu-plugin.h>

QEMU_PLUGIN_EXPORT int qemu_plugin_version = QEMU_PLUGIN_VERSION;

enum { SCALAR, VSETVL, VLOAD, VSTORE, VGATHER, VALU, CLASSES };
static const char *const class_name[CLASSES] = {"scalar", "vsetvl",  "vload",
                                                "vstore", "vgather", "valu"};

typedef struct {
  uint64_t executed[CLASSES];
} Counts;

static struct qemu_plugin_scoreboard *counts; /* of each virtual CPU */
static qemu_plugin_u64 executed[CLASSES];
static gboolean is_riscv;

static int class_of(uint32_t code, size_t length)
{
  enum { LOAD_FP = 0x07, STORE_FP = 0x27, OP_V = 0x57 };     /* bits 6 to 0 */
  enum { OPIVV = 0, OPIVI = 3, OPIVX = 4, OPCFG = 7 };       /* bits 14 to 12 */
  enum { VRGATHER = 0x0c, VRGATHEREI16_OR_VSLIDEUP = 0x0e }; /* bits 31 to 26 */
  uint32_t opcode = code & 0x7f, funct3 = (code >> 12) & 7, funct6 = code >> 26;

  if (!is_riscv || length != 4)
    return SCALAR;
  if (opcode == OP_V) {
    if (funct3 == OPCFG)
      return VSETVL;
    if (funct6 == VRGATHER && (funct3 == OPIVV || funct3 == OPIVI || funct3 == OPIVX))
      return VGATHER;
    if (funct6 == VRGATHEREI16_OR_VSLIDEUP && funct3 == OPIVV)
      return VGATHER;
    return VALU;
  }
  if (funct3 == 0 || funct3 >= 5) { /* the widths of vector elements */
    if (opcode == LOAD_FP)
      return VLOAD;
    if (opcode == STORE_FP)
      return VSTORE;
  }
  return SCALAR;
}

static void translate(struct qemu_plugin_tb *block, void *data)
{
  size_t n = qemu_plugin_tb_n_insns(block);

  for (size_t i = 0; i < n; i++) {
    struct qemu_plugin_insn *insn = qemu_plugin_tb_get_insn(block, i);
    uint32_t code = 0;

    qemu_plugin_insn_data(insn, &code, sizeof code);
    qemu_plugin_register_vcpu_insn_exec_inline_per_vcpu(
        insn, QEMU_PLUGIN_INLINE_ADD_U64, executed[class_of(code, qemu_plugin_insn_size(insn))], 1);
  }
}

static void at_exit(void *data)
{
  g_autoptr(GString) line = g_string_new(NULL);
  uint64_t total = 0;

  for (int c = 0; c < CLASSES; c++)
    total += qemu_plugin_u64_sum(executed[c]);
  g_string_append_printf(line, "total=%" PRIu64, total);
  for (int c = 0; is_riscv && c < CLASSES; c++)
    g_string_append_printf(line, " %s=%" PRIu64, class_name[c], qemu_plugin_u64_sum(executed[c]));
  g_string_append_c(line, '\n');
  qemu_plugin_outs(line->str);
  qemu_plugin_scoreboard_free(counts);
}

QEMU_PLUGIN_EXPORT int qemu_plugin_install(qemu_plugin_id_t id, const qemu_info_t *info, int argc,
                                           char **argv)
{
  is_riscv = g_str_has_prefix(info->target_name, "riscv");
  counts = qemu_plugin_scoreboard_new(sizeof(Counts));
  for (int c = 0; c < CLASSES; c++)
    executed[c] = qemu_plugin_scoreboard_u64_in_struct(counts, Counts, executed[c]);
  qemu_plugin_register_vcpu_tb_trans_cb(id, translate, NULL);
  qemu_plugin_register_atexit_cb(id, at_exit, NULL);
  return 0;
}
