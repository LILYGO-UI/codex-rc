#include "pages/remote/remote_view.hpp"
#include "app_identity.h"
#include "components/components.hpp"
#include "pages/remote/pair_code_input.hpp"
#include "pages/remote/remote_palette.hpp"
#include <cm0/input.h>
#include <cm0/typography.h>
#include <cstring>

namespace codex_rc {
namespace {
using namespace components;
using namespace palette;
void font(lv_obj_t *o, int size)
{
    if (auto *f = lilygo_ui_font_get(size)) lv_obj_set_style_text_font(o, f, 0);
}
void visible(lv_obj_t *o, bool show)
{
    if (show)
        lv_obj_remove_flag(o, LV_OBJ_FLAG_HIDDEN);
    else
        lv_obj_add_flag(o, LV_OBJ_FLAG_HIDDEN);
}
void enabled(lv_obj_t *o, bool on)
{
    if (on)
        lv_obj_remove_state(o, LV_STATE_DISABLED);
    else
        lv_obj_add_state(o, LV_STATE_DISABLED);
}
lv_obj_t *box(lv_obj_t *parent, lv_flex_flow_t flow, int gap = 8)
{
    auto *o = lv_obj_create(parent);
    lv_obj_remove_style_all(o);
    lv_obj_set_size(o, LV_PCT(100), LV_SIZE_CONTENT);
    lv_obj_set_flex_flow(o, flow);
    lv_obj_set_style_pad_gap(o, gap, 0);
    lv_obj_remove_flag(o, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_remove_flag(o, LV_OBJ_FLAG_CLICKABLE);
    return o;
}
void scroll_vertically(lv_obj_t *region)
{
    // Read-only content still needs a pointer target for swiping the region.
    lv_obj_add_flag(region, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_add_flag(region, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_scroll_dir(region, LV_DIR_VER);
}
lv_obj_t *label(lv_obj_t *parent, const std::string &text, int size = 22, unsigned color = color_text)
{
    auto *l = lv_label_create(parent);
    font(l, size);
    lv_obj_set_style_text_color(l, lv_color_hex(color), 0);
    lv_label_set_text(l, text.c_str());
    lv_obj_set_width(l, LV_PCT(100));
    lv_label_set_long_mode(l, LV_LABEL_LONG_MODE_WRAP);
    return l;
}
lv_obj_t *compact_label(lv_obj_t *parent, const char *text, int size, unsigned color)
{
    auto *l = label(parent, text, size, color);
    lv_obj_set_width(l, LV_SIZE_CONTENT);
    return l;
}
void fill(lv_obj_t *o, unsigned color, int radius)
{
    lv_obj_set_style_bg_opa(o, LV_OPA_COVER, 0);
    lv_obj_set_style_bg_color(o, lv_color_hex(color), 0);
    lv_obj_set_style_radius(o, radius, 0);
}
lv_obj_t *dot(lv_obj_t *parent, int size, unsigned color)
{
    auto *o = lv_obj_create(parent);
    lv_obj_remove_style_all(o);
    lv_obj_remove_flag(o, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_remove_flag(o, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_set_size(o, size, size);
    fill(o, color, LV_RADIUS_CIRCLE);
    return o;
}
void set_text(lv_obj_t *l, const std::string &s)
{
    if (s != lv_label_get_text(l)) lv_label_set_text(l, s.c_str());
}
void bind(lv_obj_t *o, std::function<void()> action, lv_event_code_t event = LV_EVENT_CLICKED)
{
    auto *callback = new std::function<void()>(std::move(action));
    lv_obj_add_event_cb(
        o, [](lv_event_t *e) { (*static_cast<std::function<void()> *>(lv_event_get_user_data(e)))(); }, event,
        callback);
    lv_obj_add_event_cb(
        o, [](lv_event_t *e) { delete static_cast<std::function<void()> *>(lv_event_get_user_data(e)); },
        LV_EVENT_DELETE, callback);
}
void panel(lv_obj_t *o)
{
    fill(o, color_container_background, 14);
    lv_obj_set_style_border_width(o, 1, 0);
    lv_obj_set_style_border_color(o, lv_color_hex(color_border), 0);
    lv_obj_set_style_pad_all(o, 16, 0);
}
void signature(std::string &key, const std::string &value)
{
    key += std::to_string(value.size());
    key += ':';
    key += value;
}
}  // namespace
lv_obj_t *RemoteView::button(lv_obj_t *parent, const char *name, const std::string &text, Action action, bool secondary)
{
    auto *b = lv_button_create(parent);
    lv_obj_remove_style_all(b);
    lv_obj_set_name_static(b, name);
    lv_obj_set_height(b, 46);
    lv_obj_set_width(b, LV_SIZE_CONTENT);
    lv_obj_set_style_pad_hor(b, parent == nav_ ? 6 : 16, 0);
    lv_obj_set_style_pad_ver(b, 0, 0);
    fill(b, secondary ? color_container_background : color_action, 8);
    lv_obj_set_style_bg_color(b, lv_color_hex(secondary ? color_page_background : palette::link), LV_STATE_PRESSED);
    if (secondary) {
        lv_obj_set_style_border_width(b, 1, 0);
        lv_obj_set_style_border_color(b, lv_color_hex(color_border), 0);
    }
    // Keep the keyboard outline inside the button even at the edge of a clipped row.
    constexpr int focus_width = 2;
    lv_obj_set_style_outline_width(b, focus_width, LV_STATE_FOCUS_KEY);
    lv_obj_set_style_outline_pad(b, -focus_width, LV_STATE_FOCUS_KEY);
    lv_obj_set_style_outline_color(b, lv_color_hex(secondary ? palette::link : terminal_signal), LV_STATE_FOCUS_KEY);
    lv_obj_set_style_bg_color(b, lv_color_hex(color_border), LV_STATE_DISABLED);
    lv_obj_set_style_text_color(b, lv_color_hex(secondary ? color_container_title : color_container_background), 0);
    lv_obj_set_style_text_color(b, lv_color_hex(muted), LV_STATE_DISABLED);
    auto *l = lv_label_create(b);
    font(l, 20);
    lv_label_set_text(l, text.c_str());
    lv_obj_center(l);
    bind(b, std::move(action));
    return b;
}
void RemoteView::entry(const char *name, const std::string &title, const std::string &subtitle, Action action)
{
    auto *row = box(list_, LV_FLEX_FLOW_ROW, 12);
    panel(row);
    lv_obj_set_flex_align(row, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    lv_obj_set_name_static(row, name);
    lv_obj_add_flag(row, LV_OBJ_FLAG_CLICKABLE);
    auto *copy = box(row, LV_FLEX_FLOW_COLUMN, 4);
    lv_obj_set_width(copy, 0);
    lv_obj_set_flex_grow(copy, 1);
    label(copy, title, 22, components::color_container_title);
    if (!subtitle.empty()) label(copy, subtitle, 16, subtitle == "Awaiting approval" ? warning : muted);
    compact_label(row, LV_SYMBOL_RIGHT, 14, muted);
    bind(row, std::move(action));
}
void RemoteView::watch_input(lv_obj_t *input)
{
    auto cb = [](lv_event_t *e) {
        auto *self   = static_cast<RemoteView *>(lv_event_get_user_data(e));
        auto *target = static_cast<lv_obj_t *>(lv_event_get_target(e));
        if (cm0_input_hardware_keyboard_present()) return;
        lv_keyboard_set_mode(self->keyboard_,
                             target == self->pair_input_ ? self->pair_keypad_mode() : LV_KEYBOARD_MODE_TEXT_LOWER);
        lv_keyboard_set_textarea(self->keyboard_, target);
        visible(self->keyboard_, true);
        lv_obj_update_layout(self->surface_);
        if (target == self->pair_input_) lv_obj_scroll_to_view_recursive(self->pair_connect_, LV_ANIM_OFF);
        lv_obj_scroll_to_view_recursive(target, LV_ANIM_OFF);
    };
    lv_obj_add_event_cb(input, cb, LV_EVENT_CLICKED, this);
}
lv_keyboard_mode_t RemoteView::pair_keypad_mode() const
{
    return lv_obj_get_content_height(surface_) < 640 ? LV_KEYBOARD_MODE_USER_2 : LV_KEYBOARD_MODE_USER_1;
}
void RemoteView::close_keyboard()
{
    lv_keyboard_set_textarea(keyboard_, nullptr);
    visible(keyboard_, false);
}
lv_obj_t *RemoteView::field(lv_obj_t *parent, const char *name, const char *hint, int limit, const char *accepted)
{
    auto *input = lv_textarea_create(parent);
    lv_obj_set_name_static(input, name);
    lv_obj_set_width(input, LV_PCT(100));
    font(input, 22);
    lv_textarea_set_one_line(input, true);
    lv_textarea_set_max_length(input, limit);
    lv_textarea_set_accepted_chars_static(input, accepted);
    lv_textarea_set_placeholder_text(input, hint);
    lv_obj_set_style_border_color(input, lv_color_hex(color_border), 0);
    lv_obj_set_style_border_color(input, lv_color_hex(palette::link), LV_STATE_FOCUSED);
    watch_input(input);
    return input;
}

void RemoteView::update_pair_progress()
{
    const auto count = std::strlen(lv_textarea_get_text(pair_input_));
    const bool ready = count == pair_code_length;
    lv_label_set_text_fmt(pair_count_, "%u / %u", static_cast<unsigned>(count),
                          static_cast<unsigned>(pair_code_length));
    fill(pair_count_, ready ? link_surface : color_page_background, LV_RADIUS_CIRCLE);
    lv_obj_set_style_text_color(pair_count_, lv_color_hex(ready ? palette::link : muted), 0);
    enabled(pair_connect_, ready);
}

void RemoteView::submit_pair()
{
    if (vm_.mode != RemoteVM::Offline || lv_obj_has_state(pair_connect_, LV_STATE_DISABLED)) return;
    close_keyboard();
    vm_.pair(lv_textarea_get_text(pair_input_), lv_textarea_get_text(address_input_));
    if (vm_.mode == RemoteVM::Connecting) lv_textarea_set_text(pair_input_, "");
}

void RemoteView::create_pairing(lv_obj_t *parent)
{
    host_panel_ = box(parent, LV_FLEX_FLOW_COLUMN, 0);
    lv_obj_set_name_static(host_panel_, "pair_viewport");
    lv_obj_set_height(host_panel_, 0);
    lv_obj_set_flex_grow(host_panel_, 1);
    scroll_vertically(host_panel_);
    lv_obj_set_style_pad_all(host_panel_, 18, 0);

    // Center short content, but let the canvas grow and scroll when the keyboard or extra fields need room.
    auto *canvas = box(host_panel_, LV_FLEX_FLOW_COLUMN, 0);
    lv_obj_set_style_min_height(canvas, LV_PCT(100), 0);
    lv_obj_set_flex_align(canvas, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    pair_layout_ = box(canvas, LV_FLEX_FLOW_COLUMN, 24);
    guide_       = box(pair_layout_, LV_FLEX_FLOW_COLUMN, 12);
    lv_obj_set_name_static(guide_, "pair_guide");
    auto *route = box(guide_, LV_FLEX_FLOW_ROW, 8);
    lv_obj_set_flex_align(route, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    auto endpoint = [&](const char *icon) {
        auto *node = compact_label(route, icon, 22, palette::link);
        fill(node, link_surface, 10);
        lv_obj_set_style_pad_all(node, 8, 0);
    };
    endpoint(u8"\uf109");  // Laptop and handheld, joined by the Wi-Fi link.
    dot(route, 4, palette::link);
    compact_label(route, LV_SYMBOL_WIFI, 16, palette::link);
    dot(route, 4, palette::link);
    endpoint(u8"\uf3cd");
    label(guide_, "Connect to a computer", 36, color_container_title);
    label(guide_, "Install the host, then connect both devices to the same Wi-Fi network.", 20, muted);

    auto *setup = box(guide_, LV_FLEX_FLOW_COLUMN, 8);
    panel(setup);
    lv_obj_set_name_static(setup, "host_setup");
    label(setup, "Install the Codex RC host", 22, color_container_title);
    static constexpr char agent_prompt_text[] =
        "Ask Codex: \"Install the Codex RC host from this repository and start the bridge.\"";
    auto *agent_prompt = label(setup, agent_prompt_text, 17, color_container_title);
    lv_obj_set_name_static(agent_prompt, "host_agent_prompt");
    label(setup, "Or run this from the codex-rc folder.", 16, muted);
    auto *setup_command = box(setup, LV_FLEX_FLOW_ROW, 10);
    lv_obj_set_flex_align(setup_command, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_START);
    auto *setup_prompt = compact_label(setup_command, "$", 20, palette::link);
    auto *setup_code   = label(setup_command, "sh host/start-bridge.sh", 19, color_container_title);
    lv_obj_set_name_static(setup_code, "host_setup_command");
    lv_obj_set_width(setup_code, 0);
    lv_obj_set_flex_grow(setup_code, 1);
    label(setup, "This installs missing host helpers and starts the bridge.", 16, muted);

    auto *terminal = box(guide_, LV_FLEX_FLOW_COLUMN, 8);
    fill(terminal, color_action, 14);
    lv_obj_set_style_pad_all(terminal, 18, 0);
    auto *terminal_bar = box(terminal, LV_FLEX_FLOW_ROW, 6);
    lv_obj_set_flex_align(terminal_bar, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    auto *caption = label(terminal_bar, "Get a pairing code", 16, terminal_signal);
    lv_obj_set_width(caption, 0);
    lv_obj_set_flex_grow(caption, 1);
    auto *platform = lv_dropdown_create(terminal_bar);
    lv_obj_set_name_static(platform, "pair_host_os");
    lv_dropdown_set_options_static(platform, "Mac / Linux\nWindows");
    lv_obj_set_size(platform, 132, 44);
    font(platform, 16);
    lv_obj_set_style_pad_hor(platform, 10, 0);
    lv_obj_set_style_bg_opa(platform, LV_OPA_TRANSP, 0);
    lv_obj_set_style_border_width(platform, 0, 0);
    lv_obj_set_style_text_color(platform, lv_color_hex(color_container_background), 0);
    auto *menu = lv_dropdown_get_list(platform);
    font(menu, 18);
    lv_obj_set_style_text_line_space(menu, 16, 0);
    auto *command = box(terminal, LV_FLEX_FLOW_ROW, 10);
    lv_obj_set_flex_align(command, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_START);
    auto *prompt = compact_label(command, "$", 20, terminal_signal);
    auto *code   = label(command, "~/.local/bin/codex-rc pair", 20, color_container_background);
    lv_obj_set_width(code, 0);
    lv_obj_set_flex_grow(code, 1);
    static constexpr char mac_hint[] = "On macOS and Linux, run this command in Terminal.";
    auto *hint = label(guide_, mac_hint, 16, muted);
    bind(
        platform,
        [platform, code, prompt, hint, setup_code, setup_prompt] {
            const bool windows = lv_dropdown_get_selected(platform) == 1;
            set_text(prompt, windows ? ">" : "$");
            set_text(code, windows ? ".\\codex-rc.cmd pair" : "~/.local/bin/codex-rc pair");
            set_text(setup_prompt, windows ? ">" : "$");
            set_text(setup_code, windows ? "host\\start-bridge.bat" : "sh host/start-bridge.sh");
            set_text(hint, windows ? "Open PowerShell in %LOCALAPPDATA%\\LilyGo\\CodexRC\\bin."
                                   : mac_hint);
        },
        LV_EVENT_VALUE_CHANGED);
    lv_obj_set_name_static(code, "pair_command");

    form_ = box(pair_layout_, LV_FLEX_FLOW_COLUMN, 14);
    lv_obj_set_name_static(form_, "pair_form");
    panel(form_);
    lv_obj_set_style_radius(form_, 18, 0);
    lv_obj_set_style_pad_all(form_, 20, 0);
    auto *title_row = box(form_, LV_FLEX_FLOW_ROW, 8);
    lv_obj_set_flex_align(title_row, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    auto *title = label(title_row, "Pairing code", 28, color_container_title);
    lv_obj_set_width(title, 0);
    lv_obj_set_flex_grow(title, 1);
    pair_count_ = compact_label(title_row, "", 16, muted);
    lv_obj_set_name_static(pair_count_, "pair_progress");
    lv_obj_set_style_pad_hor(pair_count_, 9, 0);
    lv_obj_set_style_pad_ver(pair_count_, 4, 0);
    label(form_, "Single use. Expires in 5 minutes.", 18, muted);
    pair_input_ = create_pair_code_input(form_);
    watch_input(pair_input_);
    pair_notice_ = label(form_, "", 18, warning);
    lv_obj_set_name_static(pair_notice_, "pair_notice");
    fill(pair_notice_, warning_surface, 8);
    lv_obj_set_style_pad_all(pair_notice_, 10, 0);
    pair_connect_ = button(form_, "pair_connect", "Pair and connect", [this] { submit_pair(); });
    lv_obj_set_size(pair_connect_, LV_PCT(100), 52);
    lv_obj_add_event_cb(
        pair_input_,
        [](lv_event_t *e) { static_cast<RemoteView *>(lv_event_get_user_data(e))->update_pair_progress(); },
        LV_EVENT_VALUE_CHANGED, this);
    lv_obj_add_event_cb(
        pair_input_, [](lv_event_t *e) { static_cast<RemoteView *>(lv_event_get_user_data(e))->submit_pair(); },
        LV_EVENT_READY, this);
    update_pair_progress();
    reconnect_ = button(
        form_, "reconnect", "Reconnect",
        [this] {
            close_keyboard();
            vm_.reconnect(lv_textarea_get_text(address_input_));
        },
        true);
    lv_obj_set_width(reconnect_, LV_PCT(100));

    auto disclosure = [this](lv_obj_t *parent, const char *name, const char *text) {
        auto *row = lv_button_create(parent);
        lv_obj_set_name_static(row, name);
        lv_obj_set_size(row, LV_PCT(100), 48);
        lv_obj_set_flex_flow(row, LV_FLEX_FLOW_ROW);
        lv_obj_set_flex_align(row, LV_FLEX_ALIGN_SPACE_BETWEEN, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
        lv_obj_set_style_bg_opa(row, LV_OPA_TRANSP, 0);
        lv_obj_set_style_shadow_width(row, 0, 0);
        lv_obj_set_style_radius(row, 0, 0);
        lv_obj_set_style_border_width(row, 1, 0);
        lv_obj_set_style_border_side(row, LV_BORDER_SIDE_TOP, 0);
        lv_obj_set_style_border_color(row, lv_color_hex(color_border), 0);
        lv_obj_set_style_pad_all(row, 0, 0);
        compact_label(row, text, 18, color_container_title);
        auto *arrow   = compact_label(row, LV_SYMBOL_DOWN, 14, muted);
        auto *section = box(parent, LV_FLEX_FLOW_COLUMN, 10);
        visible(section, false);
        bind(row, [this, section, arrow] {
            close_keyboard();
            const bool open = lv_obj_has_flag(section, LV_OBJ_FLAG_HIDDEN);
            visible(section, open);
            set_text(arrow, open ? LV_SYMBOL_UP : LV_SYMBOL_DOWN);
        });
        return section;
    };
    auto *advanced = disclosure(form_, "connection_options", "Connection options");
    label(advanced, "Address shown on your computer", 18, color_container_title);
    address_input_  = field(advanced, "lan_address", "IP address and port", 40, "0123456789.:");
    auto *ssh_panel = disclosure(advanced, "show_ssh", "Use SSH");
    host_input_     = field(ssh_panel, "host_input", "SSH alias or user@host", 160,
                            "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_.@");
    lv_textarea_set_text(host_input_, vm_.host.c_str());
    auto *ssh = button(ssh_panel, "connect", "Connect with SSH", [this] {
        close_keyboard();
        vm_.connect(lv_textarea_get_text(host_input_));
    });
    lv_obj_set_width(ssh, LV_PCT(100));
    for (auto *input : {pair_input_, address_input_, host_input_}) {
        lv_obj_add_event_cb(
            input, [](lv_event_t *e) { static_cast<RemoteView *>(lv_event_get_user_data(e))->vm_.dismiss_notice(); },
            LV_EVENT_VALUE_CHANGED, this);
    }

    waiting_ = box(canvas, LV_FLEX_FLOW_COLUMN, 14);
    panel(waiting_);
    lv_obj_set_name_static(waiting_, "pair_waiting");
    lv_obj_set_style_max_width(waiting_, 440, 0);
    lv_obj_set_style_pad_all(waiting_, 24, 0);
    compact_label(waiting_, LV_SYMBOL_LOOP, 28, palette::link);
    label(waiting_, "Connecting to your computer…", 28, color_container_title);
    label(waiting_, "Check that Codex RC is running on your computer.", 18, muted);
    button(waiting_, "cancel_connection", "Cancel", [this] { vm_.disconnect(); }, true);

    lv_obj_add_event_cb(
        host_panel_,
        [](lv_event_t *e) {
            auto *self            = static_cast<RemoteView *>(lv_event_get_user_data(e));
            const bool wide       = lv_obj_get_content_width(self->host_panel_) >= 760;
            const bool short_view = lv_obj_get_height(self->host_panel_) < 500;
            lv_obj_set_style_pad_ver(self->host_panel_, short_view ? 2 : 18, 0);
            lv_obj_set_style_max_width(self->pair_layout_, wide ? 1020 : 540, 0);
            // Keep the setup instructions before the form so the first connection starts with host installation.
            const auto stacked = LV_FLEX_FLOW_COLUMN;
            lv_obj_set_flex_flow(self->pair_layout_, wide ? LV_FLEX_FLOW_ROW : stacked);
            lv_obj_set_style_pad_gap(self->pair_layout_, wide ? 36 : 24, 0);
            lv_obj_set_width(self->guide_, wide ? LV_PCT(40) : LV_PCT(100));
            lv_obj_set_width(self->form_, wide ? 0 : LV_PCT(100));
            lv_obj_set_flex_grow(self->form_, wide ? 1 : 0);
        },
        LV_EVENT_SIZE_CHANGED, this);
}

void RemoteView::create(lv_obj_t *parent)
{
    surface_ = components::create_page(parent);
    lv_obj_set_style_pad_gap(surface_, 0, 0);
    auto *header = box(surface_, LV_FLEX_FLOW_ROW, 6);
    lv_obj_set_flex_align(header, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    lv_obj_set_style_pad_hor(header, 12, 0);
    lv_obj_set_style_pad_ver(header, 12, 0);
    fill(header, color_container_background, 0);
    lv_obj_set_style_border_side(header, LV_BORDER_SIDE_BOTTOM, 0);
    lv_obj_set_style_border_width(header, 1, 0);
    lv_obj_set_style_border_color(header, lv_color_hex(color_border), 0);
    auto *mark = compact_label(header, u8"\uf120", 18, terminal_signal);
    fill(mark, color_action, 9);
    lv_obj_set_style_pad_all(mark, 8, 0);
    auto *brand = label(header, CODEX_RC_APP_NAME, 24, color_container_title);
    lv_obj_set_width(brand, 0);
    lv_obj_set_flex_grow(brand, 1);
    auto *status = box(header, LV_FLEX_FLOW_ROW, 7);
    lv_obj_set_width(status, LV_SIZE_CONTENT);
    lv_obj_set_flex_align(status, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    fill(status, color_page_background, LV_RADIUS_CIRCLE);
    lv_obj_set_style_pad_hor(status, 12, 0);
    lv_obj_set_style_pad_ver(status, 5, 0);
    status_dot_ = dot(status, 8, muted);
    badge_      = compact_label(status, "", 16, muted);
    lv_obj_set_name_static(badge_, "connection_status");
    create_pairing(surface_);
    body_ = box(surface_, LV_FLEX_FLOW_COLUMN, 12);
    lv_obj_set_flex_grow(body_, 1);
    lv_obj_set_height(body_, 0);
    lv_obj_set_style_pad_all(body_, 16, 0);
    auto *top = box(body_, LV_FLEX_FLOW_ROW_WRAP);
    lv_obj_set_flex_align(top, LV_FLEX_ALIGN_SPACE_BETWEEN, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    heading_ = label(top, "", 28, components::color_container_title);
    lv_obj_set_width(heading_, LV_PCT(100));
    lv_label_set_long_mode(heading_, LV_LABEL_LONG_MODE_DOTS);
    nav_       = box(top, LV_FLEX_FLOW_ROW_WRAP, 6);
    auto adapt = [](lv_event_t *event) {
        auto *self      = static_cast<RemoteView *>(lv_event_get_user_data(event));
        auto *bar       = static_cast<lv_obj_t *>(lv_event_get_target(event));
        const bool wide = lv_obj_get_content_width(bar) >= 700;
        lv_obj_set_flex_flow(bar, wide ? LV_FLEX_FLOW_ROW : LV_FLEX_FLOW_COLUMN);
        lv_obj_set_width(self->heading_, wide ? 0 : LV_PCT(100));
        lv_obj_set_flex_grow(self->heading_, wide ? 1 : 0);
        lv_obj_set_width(self->nav_, wide ? LV_SIZE_CONTENT : LV_PCT(100));
    };
    lv_obj_add_event_cb(top, adapt, LV_EVENT_SIZE_CHANGED, this);
    scroll_vertically(body_);
    notice_ = label(body_, "", 17, warning);
    lv_obj_set_name_static(notice_, "remote_notice");
    list_ = box(body_, LV_FLEX_FLOW_COLUMN, 8);
    lv_obj_set_name_static(list_, "remote_list");
    scroll_vertically(list_);
    lv_obj_set_flex_grow(list_, 1);
    lv_obj_set_height(list_, 0);
    composer_ = box(body_, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(composer_, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    input_ = lv_textarea_create(composer_);
    lv_obj_set_name_static(input_, "instruction");
    font(input_, 20);
    lv_textarea_set_one_line(input_, true);
    lv_textarea_set_max_length(input_, 4096);
    lv_textarea_set_placeholder_text(input_, "Message Codex");
    lv_obj_set_width(input_, 0);
    lv_obj_set_flex_grow(input_, 1);
    watch_input(input_);
    send_     = button(composer_, "send", "Send", [this] {
        Command c("send");
        c.thread = editing_thread_;
        c.turn   = editing_turn_;
        c.text   = lv_textarea_get_text(input_);
        if (!c.text.empty() && vm_.execute(c)) close_keyboard();
    });
    keyboard_ = lv_keyboard_create(surface_);
    font(keyboard_, 18);
    lv_obj_set_width(keyboard_, LV_PCT(100));
    lv_obj_set_height(keyboard_, LV_PCT(32));
    lv_obj_set_style_max_height(keyboard_, 280, 0);
    static const char *const keypad[] = {
        "1", "2", "3", "\n", "4", "5", "6", "\n", "7", "8", "9", "\n", LV_SYMBOL_BACKSPACE, "0", LV_SYMBOL_OK, ""};
    constexpr auto digit   = static_cast<lv_buttonmatrix_ctrl_t>(LV_BUTTONMATRIX_CTRL_NO_REPEAT | 1);
    constexpr auto edit    = static_cast<lv_buttonmatrix_ctrl_t>(1);
    constexpr auto confirm = static_cast<lv_buttonmatrix_ctrl_t>(LV_KEYBOARD_CTRL_BUTTON_FLAGS | 1);
    static const lv_buttonmatrix_ctrl_t keys[] = {digit, digit, digit, digit, digit, digit,
                                                  digit, digit, digit, edit,  digit, confirm};
    lv_keyboard_set_map(keyboard_, LV_KEYBOARD_MODE_USER_1, keypad, keys);
    static const char *const short_keypad[]          = {"1", "2", "3", "4", "5", LV_SYMBOL_BACKSPACE, "\n",
                                                        "6", "7", "8", "9", "0", LV_SYMBOL_OK,        ""};
    static const lv_buttonmatrix_ctrl_t short_keys[] = {digit, digit, digit, digit, digit, edit,
                                                        digit, digit, digit, digit, digit, confirm};
    lv_keyboard_set_map(keyboard_, LV_KEYBOARD_MODE_USER_2, short_keypad, short_keys);
    lv_obj_set_name_static(keyboard_, "remote_keyboard");
    lv_obj_set_style_min_height(keyboard_, 108, 0);
    lv_obj_set_style_bg_color(keyboard_, lv_color_hex(color_page_background), 0);
    lv_obj_set_style_pad_all(keyboard_, 6, 0);
    lv_obj_set_style_pad_gap(keyboard_, 5, 0);
    lv_obj_set_style_bg_color(keyboard_, lv_color_hex(color_container_background), LV_PART_ITEMS);
    lv_obj_set_style_bg_color(keyboard_, lv_color_hex(color_action), LV_PART_ITEMS | LV_STATE_CHECKED);
    lv_obj_set_style_text_color(keyboard_, lv_color_hex(color_container_background), LV_PART_ITEMS | LV_STATE_CHECKED);
    lv_obj_set_style_radius(keyboard_, 8, LV_PART_ITEMS);
    lv_obj_add_event_cb(
        surface_,
        [](lv_event_t *e) {
            auto *self = static_cast<RemoteView *>(lv_event_get_user_data(e));
            if (lv_keyboard_get_textarea(self->keyboard_) == self->pair_input_)
                lv_keyboard_set_mode(self->keyboard_, self->pair_keypad_mode());
        },
        LV_EVENT_SIZE_CHANGED, this);
    close_keyboard();
    auto done = [](lv_event_t *e) { static_cast<RemoteView *>(lv_event_get_user_data(e))->close_keyboard(); };
    lv_obj_add_event_cb(
        keyboard_,
        [](lv_event_t *e) {
            auto *self = static_cast<RemoteView *>(lv_event_get_user_data(e));
            if (lv_keyboard_get_textarea(self->keyboard_) == self->pair_input_ &&
                !lv_obj_has_state(self->pair_connect_, LV_STATE_DISABLED))
                self->submit_pair();
            else
                self->close_keyboard();
        },
        LV_EVENT_READY, this);
    lv_obj_add_event_cb(keyboard_, done, LV_EVENT_CANCEL, this);
    lv_subject_add_observer_obj(
        vm_.revision.get(),
        [](lv_observer_t *obs, lv_subject_t *) {
            static_cast<RemoteView *>(lv_observer_get_user_data(obs))->dirty_ = true;
        },
        surface_, this);
    timer_ = lv_timer_create(
        [](lv_timer_t *timer) {
            auto *self = static_cast<RemoteView *>(lv_timer_get_user_data(timer));
            self->vm_.tick();
            if (self->dirty_) self->render();
        },
        60, this);
    render();
}
RemoteView::~RemoteView()
{
    if (timer_) lv_timer_delete(timer_);
    if (surface_) lv_obj_delete(surface_);
}
void RemoteView::render()
{
    dirty_        = false;
    const auto &s = vm_.state;
    const bool on = vm_.mode == RemoteVM::Online, detail = on && !s.thread.empty();
    std::string screen = detail ? "thread/" + s.thread
                         : on   ? (s.browsing ? "project/" + s.project : "projects")
                                : (vm_.mode == RemoteVM::Connecting ? "connecting" : "host");
    if (screen != previous_screen_) close_keyboard();
    if (editing_thread_ != s.thread) {
        if (!editing_thread_.empty()) drafts_[editing_thread_] = lv_textarea_get_text(input_);
        editing_thread_ = s.thread;
        lv_textarea_set_text(input_, editing_thread_.empty() ? "" : drafts_[editing_thread_].c_str());
    }
    if (vm_.send_ack != last_ack_) {
        if (vm_.sent_thread == editing_thread_ && vm_.sent_text == lv_textarea_get_text(input_))
            lv_textarea_set_text(input_, "");
        if (drafts_[vm_.sent_thread] == vm_.sent_text) drafts_.erase(vm_.sent_thread);
        last_ack_ = vm_.send_ack;
    }
    if (on) {
        std::string heading = "Desktop projects";
        if (s.browsing) {
            heading = "Unassigned tasks";
            for (const auto &p : s.projects)
                if (p.id == s.project) heading = p.name;
        }
        if (detail) heading = s.title;
        set_text(heading_, heading);
    }
    editing_turn_         = s.turn;
    const bool connecting = vm_.mode == RemoteVM::Connecting;
    set_text(badge_, on ? "Connected" : connecting ? "Connecting" : "Offline");
    const auto status_color = on ? palette::link : connecting ? warning : muted;
    lv_obj_set_style_text_color(badge_, lv_color_hex(status_color), 0);
    lv_obj_set_style_bg_color(status_dot_, lv_color_hex(status_color), 0);
    lv_obj_set_style_bg_color(lv_obj_get_parent(badge_),
                              lv_color_hex(on           ? link_surface
                                           : connecting ? warning_surface
                                                        : color_page_background),
                              0);
    visible(body_, on);
    visible(host_panel_, !on);
    visible(pair_layout_, !connecting);
    visible(waiting_, connecting);
    if (!on && screen != previous_screen_) lv_obj_scroll_to_y(host_panel_, 0, LV_ANIM_OFF);
    if (vm_.mode == RemoteVM::Offline) {
        const bool show_error =
            !vm_.notice.empty() && (screen != previous_screen_ || vm_.notice != lv_label_get_text(pair_notice_));
        visible(reconnect_, vm_.paired());
        set_text(pair_notice_, vm_.notice);
        visible(pair_notice_, !vm_.notice.empty());
        if (show_error) lv_obj_scroll_to_view_recursive(pair_notice_, LV_ANIM_OFF);
    }
    auto note = vm_.notice;
    if (note.empty() && detail && s.approvals.empty() &&
        (s.status == "Awaiting approval" || s.status == "Awaiting input"))
        note = "Check your computer for a request that needs your response.";
    set_text(notice_, note);
    visible(notice_, !note.empty());
    visible(list_, on);
    visible(composer_, detail);
    enabled(send_, detail && s.writable && !vm_.busy());
    set_text(lv_obj_get_child(send_, 0), s.turn.empty() ? "Send" : "Steer");
    std::string navkey =
        screen + (vm_.busy() ? "/busy" : "/ready") + (s.turn.empty() ? "" : "/active") + std::to_string(vm_.mode);
    if (navkey != previous_nav_) {
        previous_nav_ = navkey;
        lv_obj_clean(nav_);
        auto act = [&](const char *name, const char *text, const char *op) {
            Command c(op);
            c.project = s.project;
            c.thread  = s.thread;
            c.turn    = s.turn;
            auto *b   = button(nav_, name, text, [this, c] { vm_.execute(c); }, true);
            enabled(b, !vm_.busy());
        };
        if (on) {
            if (detail)
                act("back", s.browsing ? LV_SYMBOL_LEFT " Tasks" : LV_SYMBOL_LEFT " Projects", "tasks");
            else if (s.browsing)
                act("back", LV_SYMBOL_LEFT " Projects", "projects");
            if (!detail) act("refresh", "Refresh", "refresh");
            if (s.browsing && !detail && !s.project.empty()) act("new_thread", "New task", "new");
            if (detail && !s.turn.empty()) act("stop_turn", "Stop", "stop");
            button(nav_, "disconnect", "Disconnect", [this] { vm_.disconnect(); }, true);
        }
        visible(nav_, lv_obj_get_child_count(nav_) != 0);
    }
    std::string key = screen;
    if (detail) {
        signature(key, s.status);
        for (const auto &a : s.approvals) {
            signature(key, a.token);
            signature(key, a.detail);
        }
        for (const auto &m : s.messages) {
            signature(key, m.role);
            signature(key, m.text);
        }
    } else if (on) {
        for (const auto &e : (s.browsing ? s.tasks : s.projects)) {
            signature(key, e.id);
            signature(key, e.name);
            signature(key, e.status);
        }
        if (!s.browsing) {
            for (const auto &t : s.waiting) {
                signature(key, t.id);
                signature(key, t.name);
                signature(key, t.status);
            }
        }
        if (s.more) key += "+";
    }
    if (key != previous_list_) {
        previous_list_    = std::move(key);
        const auto scroll = lv_obj_get_scroll_y(list_);
        const bool at_end = lv_obj_get_scroll_bottom(list_) <= 4;
        lv_obj_clean(list_);
        if (detail) {
            if (s.approvals.empty()) label(list_, s.status, 16, s.status == "Awaiting approval" ? warning : muted);
            for (const auto &a : s.approvals) {
                auto *card = box(list_, LV_FLEX_FLOW_COLUMN);
                panel(card);
                lv_obj_set_name_static(card, "approval");
                auto *summary = box(card, LV_FLEX_FLOW_ROW, 10);
                lv_obj_set_flex_align(summary, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
                auto *tag = compact_label(summary, "Pending", 16, warning);
                fill(tag, warning_surface, 6);
                lv_obj_set_style_pad_hor(tag, 8, 0);
                lv_obj_set_style_pad_ver(tag, 4, 0);
                auto *title = label(summary, a.title, 22, color_container_title);
                lv_obj_set_width(title, 0);
                lv_obj_set_flex_grow(title, 1);
                auto *description = label(card, a.detail, 18);
                fill(description, color_page_background, 8);
                lv_obj_set_style_pad_all(description, 12, 0);
                auto *actions = box(card, LV_FLEX_FLOW_ROW_WRAP);
                for (const bool allow : {true, false})
                    if (allow ? a.allow : a.deny) {
                        Command c("decide");
                        c.thread = s.thread;
                        c.token  = a.token;
                        c.choice = allow ? "allow" : "deny";
                        button(
                            actions, allow ? "allow_once" : "decline",
                            allow ? (a.title == "Turn permissions" ? "Allow this turn" : "Allow once")
                                  : (a.denial == "cancel" ? "Deny and stop" : "Deny"),
                            [this, c] { vm_.execute(c); }, !allow);
                    }
            }
            if (s.messages.empty() && s.approvals.empty()) label(list_, "No messages yet", 20, muted);
            for (const auto &m : s.messages) {
                auto *card = box(list_, LV_FLEX_FLOW_COLUMN, 4);
                panel(card);
                label(card, m.role, 16, muted);
                label(card, m.text, 20);
            }
        } else if (on && s.browsing) {
            if (s.tasks.empty()) label(list_, "No tasks in this project", 22, muted);
            for (const auto &t : s.tasks) {
                Command c("open");
                c.thread = t.id;
                entry("task_entry", t.name, t.status, [this, c] { vm_.execute(c); });
            }
            if (s.more) button(list_, "more_tasks", "Load more", [this] { vm_.execute(Command("more")); }, true);
        } else if (on) {
            if (!s.waiting.empty()) {
                label(list_, "Needs attention", 16, warning);
                for (const auto &t : s.waiting) {
                    Command c("open");
                    c.thread = t.id;
                    entry("waiting_task", t.name, t.status, [this, c] { vm_.execute(c); });
                }
                label(list_, "Projects", 16, muted);
            }
            for (const auto &p : s.projects) {
                Command c("project");
                c.project = p.id;
                entry("project_entry", p.name, "", [this, c] { vm_.execute(c); });
            }
            entry("unassigned", "Unassigned tasks", "", [this] { vm_.execute(Command("project")); });
        }
        lv_obj_update_layout(list_);
        const bool bottom = detail && s.approvals.empty() && at_end;
        lv_obj_scroll_to_y(list_, bottom ? LV_COORD_MAX : screen == previous_screen_ ? scroll : 0, LV_ANIM_OFF);
        const auto approval = detail && !s.approvals.empty() ? s.approvals.front().token : std::string{};
        if (!approval.empty() && approval != shown_approval_) lv_obj_scroll_to_y(list_, 0, LV_ANIM_OFF);
        shown_approval_ = approval;
    }
    previous_screen_ = screen;
}
}  // namespace codex_rc
