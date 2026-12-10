#include "pages/remote/pair_code_input.hpp"
#include "components/components.hpp"
#include "pages/remote/remote_palette.hpp"
#include "remote/model.hpp"
#include <cm0/typography.h>
#include <algorithm>
#include <cstring>

namespace codex_rc {
namespace {
lv_area_t slot_bounds(const lv_area_t &field, int index)
{
    constexpr int gap = 8, max_slot_width = 80;
    const int width     = lv_area_get_width(&field);
    const int gaps      = (pair_code_length - 1) * gap;
    const int available = std::min(width - gaps, pair_code_length * max_slot_width);
    const int start     = field.x1 + (width - gaps - available) / 2 + index * gap;
    return {start + index * available / pair_code_length, field.y1,
            start + (index + 1) * available / pair_code_length - 1, field.y2};
}

void draw_slots(lv_event_t *e)
{
    auto *field = lv_event_get_current_target_obj(e);
    auto *layer = lv_event_get_layer(e);
    lv_area_t bounds;
    lv_obj_get_content_coords(field, &bounds);
    const char *digits = lv_textarea_get_text(field);
    const int length   = static_cast<int>(std::strlen(digits));
    const int cursor   = lv_textarea_get_cursor_pos(field);
    const bool focused = lv_obj_has_state(field, LV_STATE_FOCUSED);

    lv_draw_label_dsc_t glyph;
    lv_draw_label_dsc_init(&glyph);
    glyph.font  = lv_obj_get_style_text_font(field, LV_PART_MAIN);
    glyph.color = lv_color_hex(components::color_text);
    for (int i = 0; i < pair_code_length; ++i) {
        const auto cell = slot_bounds(bounds, i);
        if (lv_area_get_width(&cell) <= 0) return;
        const bool current = focused && i == std::min(cursor, pair_code_length - 1);
        lv_draw_rect_dsc_t tile;
        lv_draw_rect_dsc_init(&tile);
        tile.radius       = 8;
        tile.bg_opa       = LV_OPA_COVER;
        tile.bg_color     = lv_color_hex(current ? palette::link_surface : components::color_page_background);
        tile.border_width = current ? 2 : 1;
        tile.border_color = lv_color_hex(current ? palette::link : components::color_border);
        lv_draw_rect(layer, &tile, &cell);

        const char ch   = i < length ? digits[i] : '\0';
        const int mid_x = (cell.x1 + cell.x2) / 2, mid_y = (cell.y1 + cell.y2) / 2;
        if (ch) {
            const lv_point_t pos{mid_x - lv_font_get_glyph_width(glyph.font, ch, 0) / 2,
                                 mid_y - lv_font_get_line_height(glyph.font) / 2};
            lv_draw_character(layer, &glyph, &pos, ch);
        }
        // Show the insertion side even when the cursor is after the last digit.
        if (current || !ch) {
            lv_draw_rect_dsc_t mark;
            lv_draw_rect_dsc_init(&mark);
            mark.bg_opa   = LV_OPA_COVER;
            mark.bg_color = lv_color_hex(current ? palette::link : palette::muted);
            mark.radius   = 1;
            int caret_x   = mid_x;
            if (ch) caret_x = cursor > i ? cell.x2 - 4 : cell.x1 + 3;
            const lv_area_t stroke = current ? lv_area_t{caret_x, mid_y - 10, caret_x + 1, mid_y + 10}
                                             : lv_area_t{mid_x - 4, mid_y, mid_x + 4, mid_y + 1};
            lv_draw_rect(layer, &mark, &stroke);
        }
    }
}

void place_cursor(lv_event_t *e)
{
    auto *pointer = lv_indev_active();
    if (!pointer || lv_indev_get_type(pointer) != LV_INDEV_TYPE_POINTER) return;
    auto *field = lv_event_get_current_target_obj(e);
    lv_point_t point;
    lv_indev_get_point(pointer, &point);
    lv_area_t bounds;
    lv_obj_get_content_coords(field, &bounds);
    int pos = 0;
    while (pos < pair_code_length) {
        const auto cell = slot_bounds(bounds, pos);
        if (point.x <= (cell.x1 + cell.x2) / 2) break;
        ++pos;
    }
    lv_textarea_set_cursor_pos(field, pos);
    lv_obj_invalidate(field);
}
}  // namespace

lv_obj_t *create_pair_code_input(lv_obj_t *parent)
{
    auto *field = lv_textarea_create(parent);
    lv_obj_set_name_static(field, "pair_code");
    lv_textarea_set_one_line(field, true);
    lv_textarea_set_accepted_chars_static(field, "0123456789");
    lv_textarea_set_max_length(field, pair_code_length);
    lv_textarea_set_cursor_click_pos(field, false);
    lv_obj_remove_style_all(field);
    if (auto *font = lilygo_ui_font_get(36)) lv_obj_set_style_text_font(field, font, 0);
    lv_obj_set_size(field, LV_PCT(100), 64);
    lv_obj_set_style_text_opa(lv_textarea_get_label(field), LV_OPA_TRANSP, 0);
    lv_obj_set_scrollbar_mode(field, LV_SCROLLBAR_MODE_OFF);
    lv_obj_add_event_cb(field, draw_slots, LV_EVENT_DRAW_MAIN, nullptr);
    lv_obj_add_event_cb(field, place_cursor, LV_EVENT_PRESSED, nullptr);
    auto redraw = [](lv_event_t *e) { lv_obj_invalidate(lv_event_get_current_target_obj(e)); };
    for (auto event : {LV_EVENT_KEY, LV_EVENT_VALUE_CHANGED, LV_EVENT_STATE_CHANGED})
        lv_obj_add_event_cb(field, redraw, event, nullptr);
    return field;
}
}  // namespace codex_rc
