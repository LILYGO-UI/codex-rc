#pragma once

#include <string>
#include <vector>
#include <utility>

namespace codex_rc {
inline constexpr int pair_code_length = 4;

struct Entry {
    std::string id, name, status;
};
struct Message {
    std::string role, text;
};
struct Approval {
    std::string token, title, detail, denial;
    bool allow, deny;
};
struct Snapshot {
    std::vector<Entry> projects, tasks, waiting;
    std::vector<Message> messages;
    std::vector<Approval> approvals;
    std::string project, thread, title, status, turn;
    bool browsing = false, more = false, writable = false;
};
struct Event {
    enum class Type { State, Ack, Error, Fatal } type = Type::Fatal;
    int sequence                                      = 0;
    std::string message;
    Snapshot state;
};
struct Command {
    std::string op, project, thread, turn, text, token, choice;
    explicit Command(std::string operation) : op(std::move(operation))
    {
    }
    std::string encode(int sequence) const;
};
Event decode(const std::string &line);
}  // namespace codex_rc
