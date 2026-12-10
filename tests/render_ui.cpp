#include "app.hpp"

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <string>
#include <vector>
#include <chrono>
#include <thread>
#include <unistd.h>

namespace {

constexpr int kPartialRows = 80;
std::vector<lv_color32_t> framebuffer;
int display_width = 0;

void flush_display(lv_display_t *display, const lv_area_t *area, std::uint8_t *pixels)
{
    const int width   = area->x2 - area->x1 + 1;
    const auto format = lv_display_get_color_format(display);
    const auto stride = lv_draw_buf_width_to_stride(width, format);
    assert(format == LV_COLOR_FORMAT_RGB565 || format == LV_COLOR_FORMAT_XRGB8888 ||
           format == LV_COLOR_FORMAT_ARGB8888);

    for (int y = area->y1; y <= area->y2; ++y) {
        const auto *source = pixels + static_cast<std::size_t>(y - area->y1) * stride;
        const auto destination_offset =
            static_cast<std::size_t>(y) * static_cast<std::size_t>(display_width) + static_cast<std::size_t>(area->x1);
        auto *destination = framebuffer.data() + destination_offset;
        if (format == LV_COLOR_FORMAT_RGB565) {
            for (int x = 0; x < width; ++x) {
                std::uint16_t packed;
                std::memcpy(&packed, source + x * 2, sizeof(packed));
                destination[x].red   = (((packed >> 11) & 31U) * 255U + 15U) / 31U;
                destination[x].green = (((packed >> 5) & 63U) * 255U + 31U) / 63U;
                destination[x].blue  = ((packed & 31U) * 255U + 15U) / 31U;
                destination[x].alpha = 255;
            }
        } else {
            std::memcpy(destination, source, width * sizeof(*destination));
        }
    }
    lv_display_flush_ready(display);
}

bool write_ppm(const char *path, int width, int height)
{
    std::ofstream file(path, std::ios::binary);
    if (!file) return false;

    file << "P6\n" << width << ' ' << height << "\n255\n";
    for (const auto &pixel : framebuffer) {
        file.put(static_cast<char>(pixel.red));
        file.put(static_cast<char>(pixel.green));
        file.put(static_cast<char>(pixel.blue));
    }
    return file.good();
}

bool colors_differ(const lv_color32_t &left, const lv_color32_t &right)
{
    return left.red != right.red || left.green != right.green || left.blue != right.blue || left.alpha != right.alpha;
}

lv_area_t bounds(lv_obj_t *obj)
{
    lv_area_t area;
    lv_obj_get_coords(obj, &area);
    return area;
}

void check_button_focus(lv_obj_t *button)
{
    lv_obj_scroll_to_view_recursive(button, LV_ANIM_OFF);
    const auto area = bounds(button);
    const int cx = (area.x1 + area.x2) / 2, cy = (area.y1 + area.y2) / 2;
    auto edges = [&] {
        lv_refr_now(lv_obj_get_display(button));
        auto pixel = [](int x, int y) { return framebuffer.at(y * display_width + x); };
        return std::array<lv_color32_t, 4>{pixel(cx, area.y1 + 1), pixel(cx, area.y2 - 1),
                                           pixel(area.x1 + 1, cy), pixel(area.x2 - 1, cy)};
    };
    const auto idle = edges();
    lv_obj_add_state(button, LV_STATE_FOCUS_KEY);
    const auto focused = edges();
    lv_obj_remove_state(button, LV_STATE_FOCUS_KEY);
    const auto blurred = edges();
    for (std::size_t i = 0; i < idle.size(); ++i) {
        assert(colors_differ(idle[i], focused[i]));
        assert(!colors_differ(idle[i], blurred[i]));
    }
}

void tap(lv_obj_t *field, lv_point_t point)
{
    auto *pointer = lv_indev_create();
    lv_indev_set_type(pointer, LV_INDEV_TYPE_POINTER);
    lv_indev_set_display(pointer, lv_obj_get_display(field));
    lv_indev_data_t sample{};
    lv_indev_set_user_data(pointer, &sample);
    lv_indev_set_read_cb(pointer, [](lv_indev_t *input, lv_indev_data_t *data) {
        *data = *static_cast<lv_indev_data_t *>(lv_indev_get_user_data(input));
    });
    sample.point = point;
    sample.state = LV_INDEV_STATE_PRESSED;
    lv_indev_read(pointer);
    sample.state = LV_INDEV_STATE_RELEASED;
    lv_indev_read(pointer);
    lv_indev_delete(pointer);
}

}  // namespace

int main(int argc, char **argv)
{
    assert(argc == 4);
    const int width  = std::atoi(argv[1]);
    const int height = std::atoi(argv[2]);
    assert(width >= 320 && height >= 240);

    char config[] = "/tmp/codex-rc-render-XXXXXX";
    assert(mkdtemp(config));
    assert(setenv("XDG_CONFIG_HOME", config, 1) == 0);
    unsetenv("CODEX_RC_HOST");
    unsetenv("CODEX_RC_LOCAL_BRIDGE");
    unsetenv("AGENT_RC_HOST");
    unsetenv("AGENT_RC_LOCAL_BRIDGE");
    const auto record = std::filesystem::path(config) / "lilygo-ui-codex-rc" / "paired.json";
    assert(setenv("CODEX_RC_TEST_PAIR_RECORD", record.c_str(), 1) == 0);

    display_width = width;
    framebuffer.resize(static_cast<std::size_t>(width) * static_cast<std::size_t>(height));
    std::vector<lv_color32_t> draw_buffer(static_cast<std::size_t>(width) * kPartialRows);

    lv_init();
    auto *display = lv_display_create(width, height);
    assert(display);
    lv_display_set_buffers(display, draw_buffer.data(), nullptr,
                           static_cast<std::uint32_t>(draw_buffer.size() * sizeof(lv_color32_t)),
                           LV_DISPLAY_RENDER_MODE_PARTIAL);
    lv_display_set_flush_cb(display, flush_display);
    lv_display_set_default(display);

    cm0_app_context_t context{};
    context.root           = lv_screen_active();
    const auto *descriptor = cm0_app_get_descriptor();
    assert(std::string(descriptor->id) == "cc.lilygo.ui.CodexRc");
    descriptor->open(&context);
    lv_obj_update_layout(context.root);

    auto find     = [&](const char *name) { return lv_obj_find_by_name(context.root, name); };
    auto wait_for = [&](const char *name) {
        for (int i = 0; i < 300; ++i) {
            lv_tick_inc(60);
            lv_timer_handler();
            if (auto *o = find(name)) return o;
            std::this_thread::sleep_for(std::chrono::milliseconds(5));
        }
        assert(false && "missing remote control");
        return static_cast<lv_obj_t *>(nullptr);
    };
    auto click          = [&](const char *name) { lv_obj_send_event(wait_for(name), LV_EVENT_CLICKED, nullptr); };
    lv_obj_t *pair_code = wait_for("pair_code");
    assert(std::string(lv_label_get_text(find("connection_status"))) == "Offline");
    assert(lv_obj_has_flag(lv_obj_get_parent(find("host_input")), LV_OBJ_FLAG_HIDDEN));
    auto *submit      = find("pair_connect");
    auto *progress    = find("pair_progress");
    auto *viewport    = find("pair_viewport");
    auto check_layout = [&](bool wide) {
        lv_obj_update_layout(context.root);
        const auto guide = bounds(find("pair_guide")), form = bounds(find("pair_form"));
        if (wide)
            assert(guide.x2 < form.x1);
        else
            assert(guide.y2 < form.y1);
        assert(lv_obj_get_width(pair_code) >= 220 && lv_obj_get_height(pair_code) >= 44);
        assert(bounds(pair_code).x1 >= form.x1 && bounds(pair_code).x2 <= form.x2);
    };
    check_layout(width >= 800);
    assert(lv_obj_has_state(submit, LV_STATE_DISABLED));
    assert(std::string(lv_label_get_text(lv_obj_get_child(submit, 0))) == "Pair and connect");
    assert(std::string(lv_label_get_text(progress)) == "0 / 4");
    assert(std::string(lv_label_get_text(find("host_agent_prompt"))) ==
           "Ask Codex: \"Install the Codex RC host from this repository and start the bridge.\"");
    assert(std::string(lv_label_get_text(find("host_setup_command"))) == "sh host/start-bridge.sh");
    assert(!lv_obj_is_visible(find("lan_address")));
    auto snapshot = [&](const char *suffix) {
        lv_obj_update_layout(context.root);
        lv_tick_inc(20);
        lv_refr_now(display);
        assert(write_ppm((std::string(argv[3]) + suffix).c_str(), width, height));
    };
    snapshot(".pair.ppm");
    assert(std::string(lv_label_get_text(find("pair_command"))) == "~/.local/bin/codex-rc pair");
    auto *platform = find("pair_host_os");
    lv_dropdown_set_selected(platform, 1);
    lv_obj_send_event(platform, LV_EVENT_VALUE_CHANGED, nullptr);
    assert(std::string(lv_label_get_text(find("pair_command"))) == ".\\codex-rc.cmd pair");
    assert(std::string(lv_label_get_text(find("host_setup_command"))) == "host\\start-bridge.bat");
    lv_dropdown_set_selected(platform, 0);
    lv_obj_send_event(platform, LV_EVENT_VALUE_CHANGED, nullptr);

    lv_textarea_add_text(pair_code, "0a4 2");
    assert(std::string(lv_textarea_get_text(pair_code)) == "042");
    assert(std::string(lv_label_get_text(progress)) == "3 / 4");
    assert(lv_obj_has_state(submit, LV_STATE_DISABLED));
    click("pair_connect");
    assert(!lv_obj_is_visible(find("pair_waiting")));
    lv_obj_scroll_to_view_recursive(pair_code, LV_ANIM_OFF);
    auto area = bounds(pair_code);
    tap(pair_code, {area.x1 + lv_area_get_width(&area) / 2, (area.y1 + area.y2) / 2});
    auto *keypad = find("remote_keyboard");
    assert(lv_keyboard_get_textarea(keypad) == pair_code && lv_textarea_get_cursor_pos(pair_code) == 2);
    assert(bounds(pair_code).y1 >= bounds(viewport).y1 && bounds(pair_code).y2 < bounds(keypad).y1);
    if (height >= 320) assert(bounds(submit).y2 < bounds(keypad).y1);
    snapshot(".pair-keypad.ppm");
    lv_obj_send_event(keypad, LV_EVENT_CANCEL, nullptr);
    assert(!lv_obj_is_visible(keypad));
    lv_textarea_set_text(pair_code, "0000");
    uint32_t enter = LV_KEY_ENTER;
    lv_obj_send_event(pair_code, LV_EVENT_KEY, &enter);
    lv_tick_inc(60);
    lv_timer_handler();
    assert(lv_obj_is_visible(find("pair_waiting")));
    assert(std::string(lv_label_get_text(find("connection_status"))) == "Connecting");
    click("cancel_connection");
    lv_tick_inc(60);
    lv_timer_handler();
    assert(!lv_obj_is_visible(find("pair_waiting")) && !*lv_textarea_get_text(pair_code));
    lv_textarea_set_text(pair_code, "042");
    click("connection_options");
    click("show_ssh");
    lv_obj_scroll_to_view_recursive(find("host_input"), LV_ANIM_OFF);
    assert(lv_obj_is_visible(find("host_input")));
    click("connect");  // Empty SSH destination fails locally, with an inline error.
    lv_tick_inc(60);
    lv_timer_handler();
    assert(lv_obj_is_visible(find("pair_notice")));
    assert(std::string(lv_label_get_text(find("pair_notice"))) == "Enter an SSH alias or user@host.");
    click("connection_options");
    assert(!lv_obj_is_visible(find("host_input")));
    assert(std::string(lv_textarea_get_text(pair_code)) == "042");
    if (width >= 800) {
        lv_obj_set_width(viewport, 540);
        check_layout(false);
        lv_obj_set_width(viewport, LV_PCT(100));
        check_layout(true);
        assert(std::string(lv_textarea_get_text(pair_code)) == "042");
    }
    lv_textarea_set_text(pair_code, "0 4279");
    assert(std::string(lv_textarea_get_text(pair_code)) == "0427");
    assert(std::string(lv_label_get_text(progress)) == "4 / 4");
    assert(!lv_obj_has_state(submit, LV_STATE_DISABLED));
    lv_textarea_set_cursor_pos(pair_code, 3);
    lv_textarea_delete_char(pair_code);
    assert(lv_obj_has_state(submit, LV_STATE_DISABLED));
    lv_textarea_add_char(pair_code, '2');
    lv_tick_inc(60);
    lv_timer_handler();
    assert(lv_obj_has_flag(find("pair_notice"), LV_OBJ_FLAG_HIDDEN));
    lv_obj_scroll_to_y(viewport, 0, LV_ANIM_OFF);
    snapshot(".pair-ready.ppm");
    click("pair_connect");
    click("project_entry");
    click("task_entry");
    wait_for("approval");
    assert(find("allow_once") && find("decline"));
    assert(std::string(lv_label_get_text(lv_obj_get_child(find("allow_once"), 0))) == "Allow once");
    assert(std::string(lv_label_get_text(lv_obj_get_child(find("decline"), 0))) == "Deny");
    assert(std::string(lv_label_get_text(find("connection_status"))) == "Connected");
    lv_obj_update_layout(context.root);
    auto *control = find("instruction");
    assert(!lv_obj_has_flag(lv_obj_get_parent(control), LV_OBJ_FLAG_HIDDEN));
    assert(lv_obj_get_width(control) > 100);
    lv_tick_inc(20);
    lv_refr_now(display);
    const bool has_contrast = std::any_of(framebuffer.cbegin() + 1, framebuffer.cend(),
                                          [](const auto &pixel) { return colors_differ(pixel, framebuffer[0]); });
    assert(has_contrast);
    assert(write_ppm(argv[3], width, height));

    for (const char *name : {"back", "disconnect", "send"}) check_button_focus(find(name));

    click("allow_once");
    for (int i = 0; i < 300 && find("approval"); ++i) {
        lv_tick_inc(60);
        lv_timer_handler();
        std::this_thread::sleep_for(std::chrono::milliseconds(5));
    }
    assert(!find("approval"));
    lv_textarea_set_text(control, "先跑测试");
    click("send");
    for (int i = 0; i < 300 && *lv_textarea_get_text(control); ++i) {
        lv_tick_inc(60);
        lv_timer_handler();
        std::this_thread::sleep_for(std::chrono::milliseconds(5));
    }
    assert(!*lv_textarea_get_text(control));
    descriptor->close();

    descriptor->open(&context);
    wait_for("project_entry");
    assert(std::string(lv_label_get_text(find("connection_status"))) == "Connected");
    click("disconnect");
    lv_tick_inc(60);
    lv_timer_handler();
    lv_obj_scroll_to_view_recursive(find("reconnect"), LV_ANIM_OFF);
    assert(lv_obj_is_visible(find("reconnect")));
    click("reconnect");
    wait_for("project_entry");
    descriptor->close();

    // Reopening an installation with only an Agent RC pairing must also auto-connect.
    const auto legacy = std::filesystem::path(config) / "lilygo-ui-agent-rc" / "paired.json";
    std::filesystem::create_directories(legacy.parent_path());
    std::filesystem::rename(record, legacy);
    assert(setenv("CODEX_RC_TEST_PAIR_RECORD", legacy.c_str(), 1) == 0);
    descriptor->open(&context);
    wait_for("project_entry");
    descriptor->close();
    std::filesystem::remove_all(config);
    lv_display_delete(display);
    lilygo_ui_fonts_deinit();
    lv_deinit();
    return 0;
}
