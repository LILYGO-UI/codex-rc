#pragma once
#include "remote/link.hpp"
#include "remote/model.hpp"
#include "components/lv_subject.hpp"
#include <chrono>

namespace codex_rc {
class RemoteVM {
public:
    enum Mode { Offline, Connecting, Online };
    RemoteVM();
    void connect(const std::string &host);
    void pair(std::string code, const std::string &address);
    void reconnect(const std::string &address);
    bool paired() const;
    void disconnect(std::string reason = {});
    void dismiss_notice();
    void tick();
    bool execute(Command command);
    IntSubject revision{0};
    Mode mode = Offline;
    Snapshot state;
    std::string host, notice, sent_text, sent_thread;
    unsigned send_ack = 0;
    bool busy() const
    {
        return pending_ != 0;
    }

private:
    void changed();
    void open_lan(const std::string &code, const std::string &address);
    bool ssh_ = false;
    Link link_;
    int serial_ = 0, pending_ = 0;
    std::string operation_, pending_text_, pending_thread_;
    std::chrono::steady_clock::time_point deadline_;
};
}  // namespace codex_rc
