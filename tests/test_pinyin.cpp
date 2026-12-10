#include "app.hpp"
#include <cm0/input.h>

#include <cassert>
#include <cstdio>
#include <string_view>

namespace {
enum class Step { options, pair, project, task, focus, compose, touch, acknowledged, done };
Step step = Step::options;

// Feed press/release samples through the keypad already attached by AppKit.
void type_keys(std::string_view keys)
{
    auto *keypad = lv_indev_get_next(nullptr);
    while (keypad && lv_indev_get_type(keypad) != LV_INDEV_TYPE_KEYPAD) keypad = lv_indev_get_next(keypad);
    assert(keypad);
    lv_indev_data_t sample{};
    auto reader     = lv_indev_get_read_cb(keypad);
    auto *user_data = lv_indev_get_user_data(keypad);
    lv_indev_set_user_data(keypad, &sample);
    lv_indev_set_read_cb(keypad, [](lv_indev_t *indev, lv_indev_data_t *out) {
        *out = *static_cast<lv_indev_data_t *>(lv_indev_get_user_data(indev));
    });
    for (char key : keys) {
        sample.key   = key;
        sample.state = LV_INDEV_STATE_PRESSED;
        lv_indev_read(keypad);
        sample.state = LV_INDEV_STATE_RELEASED;
        lv_indev_read(keypad);
    }
    lv_indev_set_read_cb(keypad, reader);
    lv_indev_set_user_data(keypad, user_data);
}

void touch_key(lv_obj_t *keyboard, std::string_view key)
{
    for (uint32_t id = 0; const char *text = lv_buttonmatrix_get_button_text(keyboard, id); ++id) {
        if (key == text) {
            lv_buttonmatrix_set_selected_button(keyboard, id);
            lv_obj_send_event(keyboard, LV_EVENT_VALUE_CHANGED, nullptr);
            return;
        }
    }
    assert(false && "key missing from the instruction keyboard");
}

void exercise(lv_timer_t *timer)
{
    auto *ctx                    = static_cast<const cm0_app_context_t *>(lv_timer_get_user_data(timer));
    auto find                    = [&](const char *name) { return lv_obj_find_by_name(ctx->root, name); };
    auto click                   = [](lv_obj_t *obj) { lv_obj_send_event(obj, LV_EVENT_CLICKED, nullptr); };
    auto *input                  = find("instruction");
    const std::string_view draft = lv_textarea_get_text(input);
    switch (step) {
        case Step::options:
            click(find("connection_options"));
            click(find("show_ssh"));
            step = Step::pair;
            break;
        case Step::pair: {
            if (!lv_obj_get_group(find("host_input"))) return;
            const struct {
                const char *field, *text;
            } samples[] = {{"host_input", "dev@Build-Mac_2.local"},
                           {"lan_address", "192.168.1.2:41783"},
                           {"pair_code", "04 27"}};
            for (const auto &sample : samples) {
                auto *field = find(sample.field);
                lv_group_focus_obj(field);
                lv_textarea_set_text(field, "");
                type_keys(sample.text);
                const auto expected = std::string_view(sample.field) == "pair_code" ? "0427" : sample.text;
                assert(std::string_view(lv_textarea_get_text(field)) == expected);
            }
            lv_textarea_set_text(find("lan_address"), "");
            auto *pair = find("pair_code");
            lv_textarea_set_text(pair, "04");
            click(pair);
            auto *keypad = lv_obj_get_child_by_type(find("app_surface"), 0, &lv_keyboard_class);
            assert(lv_keyboard_get_textarea(keypad) == pair && lv_obj_is_visible(keypad));
            for (const char *key : {"9", LV_SYMBOL_BACKSPACE, "2", "7"}) touch_key(keypad, key);
            assert(std::string_view(lv_textarea_get_text(pair)) == "0427");
            touch_key(keypad, LV_SYMBOL_OK);
            step = Step::project;
            break;
        }
        case Step::project:
            if (auto *entry = find("project_entry")) {
                click(entry);
                step = Step::task;
            }
            break;
        case Step::task:
            if (auto *entry = find("task_entry")) {
                click(entry);
                step = Step::focus;
            }
            break;
        case Step::focus:
            if (lv_obj_is_visible(input) && lv_obj_get_group(input)) {
                lv_group_focus_obj(input);
                step = Step::compose;
            }
            break;
        case Step::compose: {
            auto *mode = lv_obj_find_by_name(lv_layer_top(), "pinyin_mode_switch");
            if (!mode || !lv_obj_is_visible(mode)) {
                std::fputs("[pinyin] optional AppKit input-method support is unavailable, skipping\n", stderr);
                step = Step::done;
                ctx->request_exit(ctx->user_data);
                break;
            }
            click(mode);
            type_keys("xian");
            auto *panel   = lv_obj_find_by_name(lv_layer_top(), "pinyin_candidates");
            auto *choices = lv_obj_get_child_by_type(panel, 0, &lv_buttonmatrix_class);
            assert(choices && lv_obj_is_visible(choices));
            assert(std::string_view(lv_buttonmatrix_get_button_text(choices, 1)) == "1 先");
            assert(!*lv_textarea_get_text(input));
            type_keys("1pao ");
            assert(std::string_view(lv_textarea_get_text(input)) == "先跑");
            click(input);
            step = Step::touch;
            break;
        }
        case Step::touch: {
            auto *keyboard = lv_obj_get_child_by_type(find("app_surface"), 0, &lv_keyboard_class);
            assert(lv_obj_is_visible(keyboard) && lv_keyboard_get_textarea(keyboard) == input);
            for (const char *key : {"c", "e", "s", "h", "i"}) touch_key(keyboard, key);
            assert(std::string_view(lv_textarea_get_text(input)) == "先跑");
            touch_key(keyboard, " ");
            assert(std::string_view(lv_textarea_get_text(input)) == "先跑测试");
            click(find("send"));
            step = Step::acknowledged;
            break;
        }
        case Step::acknowledged:
            if (!draft.empty()) return;
            // The peer checks the exact UTF-8 text before acknowledging the send.
            assert(std::string_view(lv_label_get_text(find("connection_status"))) == "Connected");
            step = Step::done;
            ctx->request_exit(ctx->user_data);
            break;
        case Step::done:
            break;
    }
}
}  // namespace

int main(int argc, char **argv)
{
    auto app = *cm0_app_get_descriptor();
    app.open = [](const cm0_app_context_t *ctx) {
        cm0_app_get_descriptor()->open(ctx);
        lv_timer_create(exercise, 100, const_cast<cm0_app_context_t *>(ctx));
    };
    const int result = cm0_app_run(argc, argv, &app);
    assert(result == 0 && step == Step::done);
    return result;
}
