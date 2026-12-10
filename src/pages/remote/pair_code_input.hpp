#pragma once
#include <lvgl.h>

namespace codex_rc {
// A single native numeric textarea with one slot per digit.
lv_obj_t *create_pair_code_input(lv_obj_t *parent);
}  // namespace codex_rc
