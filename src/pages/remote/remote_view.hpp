#pragma once
#include "pages/remote/remote_vm.hpp"
#include <functional>
#include <map>

namespace codex_rc {
class RemoteView {
public:
    explicit RemoteView(RemoteVM &vm) : vm_(vm)
    {
    }
    ~RemoteView();
    void create(lv_obj_t *parent);

private:
    using Action = std::function<void()>;
    void create_pairing(lv_obj_t *parent);
    void update_pair_progress();
    void submit_pair();
    void render();
    void close_keyboard();
    lv_keyboard_mode_t pair_keypad_mode() const;
    lv_obj_t *button(lv_obj_t *parent, const char *name, const std::string &text, Action action,
                     bool secondary = false);
    lv_obj_t *field(lv_obj_t *parent, const char *name, const char *hint, int limit, const char *accepted);
    void entry(const char *name, const std::string &title, const std::string &subtitle, Action action);
    void watch_input(lv_obj_t *input);
    RemoteVM &vm_;
    lv_obj_t *surface_ = nullptr, *body_ = nullptr, *badge_ = nullptr, *status_dot_ = nullptr, *heading_ = nullptr,
             *nav_ = nullptr, *notice_ = nullptr;
    lv_obj_t *list_ = nullptr, *composer_ = nullptr, *input_ = nullptr, *send_ = nullptr, *keyboard_ = nullptr;
    lv_obj_t *host_panel_ = nullptr, *pair_layout_ = nullptr, *guide_ = nullptr, *form_ = nullptr, *waiting_ = nullptr,
             *pair_input_ = nullptr, *pair_count_ = nullptr, *pair_connect_ = nullptr, *pair_notice_ = nullptr,
             *address_input_ = nullptr, *host_input_ = nullptr, *reconnect_ = nullptr;
    lv_timer_t *timer_ = nullptr;
    bool dirty_        = true;
    unsigned last_ack_ = 0;
    std::string previous_screen_, previous_list_, previous_nav_, editing_thread_, editing_turn_, shown_approval_;
    std::map<std::string, std::string> drafts_;
};
}  // namespace codex_rc
