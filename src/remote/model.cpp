#include "remote/model.hpp"
#include <json-c/json.h>
#include <memory>

namespace codex_rc {
namespace {
using Json = std::unique_ptr<json_object, decltype(&json_object_put)>;
json_object *field(json_object *object, const char *key)
{
    json_object *value = nullptr;
    json_object_object_get_ex(object, key, &value);
    return value;
}
std::string string(json_object *object, const char *key)
{
    auto *value = field(object, key);
    return json_object_is_type(value, json_type_string) ? json_object_get_string(value) : "";
}
// Some bridge labels double as wire identifiers on older boards. Translate only
// bridge-owned metadata; names, message bodies and command output are user data.
std::string display_label(json_object *object, const char *key)
{
    auto value = string(object, key);
    static constexpr std::pair<const char *, const char *> labels[] = {
        {"等待审批", "Awaiting approval"}, {"等待输入", "Awaiting input"}, {"运行中", "Running"},
        {"空闲", "Idle"}, {"历史任务", "Past task"}, {"异常", "Error"}, {"未知", "Unknown"},
        {"只读 · 此任务正由其他 Codex 会话使用", "Read-only: another Codex session is using this task."},
        {"执行命令", "Run command"}, {"更改文件", "Change files"}, {"本轮权限", "Turn permissions"},
        {"请在电脑处理", "Review on your computer"}, {"你", "You"}, {"命令", "Command"},
        {"文件", "Files"}, {"错误", "Error"},
    };
    for (const auto &[wire, english] : labels)
        if (value == wire) return english;
    return value;
}
bool boolean(json_object *object, const char *key)
{
    return json_object_get_boolean(field(object, key));
}
template <class Fn>
void each(json_object *object, const char *key, Fn append)
{
    auto *array = field(object, key);
    if (!json_object_is_type(array, json_type_array)) return;
    for (std::size_t i = 0; i < json_object_array_length(array); ++i) {
        auto *entry = json_object_array_get_idx(array, i);
        if (json_object_is_type(entry, json_type_object)) append(entry);
    }
}
}  // namespace
Event decode(const std::string &line)
{
    Json root(json_tokener_parse(line.c_str()), json_object_put);
    Event event;
    auto *obj       = root.get();
    const auto type = string(obj, "type");
    event.sequence  = json_object_get_int(field(obj, "seq"));
    if (type != "state") {
        if (type == "ack")
            event.type = Event::Type::Ack;
        else if (type == "error")
            event.type = Event::Type::Error;
        event.message = string(obj, "message");
        if (event.type == Event::Type::Fatal && event.message.empty())
            event.message = "Unrecognized message from your computer.";
        return event;
    }
    event.type = Event::Type::State;
    auto &s    = event.state;
    s.project  = string(obj, "project");
    s.thread   = string(obj, "thread");
    s.title    = string(obj, "title");
    s.turn     = string(obj, "turn");
    s.status   = display_label(obj, "status");
    s.browsing = boolean(obj, "browsing");
    s.more     = boolean(obj, "more");
    s.writable = boolean(obj, "writable");
    each(obj, "projects", [&](auto *p) { s.projects.push_back({string(p, "id"), string(p, "name"), {}}); });
    each(obj, "tasks",
         [&](auto *t) { s.tasks.push_back({string(t, "id"), string(t, "title"), display_label(t, "status")}); });
    each(obj, "waiting",
         [&](auto *t) { s.waiting.push_back({string(t, "id"), string(t, "title"), display_label(t, "status")}); });
    each(obj, "messages", [&](auto *m) { s.messages.push_back({display_label(m, "role"), string(m, "text")}); });
    each(obj, "approvals", [&](auto *a) {
        s.approvals.push_back({string(a, "token"), display_label(a, "title"), string(a, "detail"), string(a, "denial"),
                               boolean(a, "allow"), boolean(a, "deny")});
    });
    return event;
}
std::string Command::encode(int sequence) const
{
    Json obj(json_object_new_object(), json_object_put);
    auto add = [&](const char *key, const std::string &value) {
        json_object_object_add(obj.get(), key,
                               json_object_new_string_len(value.c_str(), static_cast<int>(value.size())));
    };
    add("op", op);
    json_object_object_add(obj.get(), "seq", json_object_new_int(sequence));
    if (op == "project" || op == "new") {
        if (project.empty())
            json_object_object_add(obj.get(), "project", nullptr);
        else
            add("project", project);
    }
    if (!thread.empty()) add("thread", thread);
    if (op == "send" || op == "stop") add("turn", turn);
    if (op == "send") add("text", text);
    if (op == "decide") {
        add("token", token);
        add("choice", choice);
    }
    return json_object_to_json_string_ext(obj.get(), JSON_C_TO_STRING_PLAIN);
}
}  // namespace codex_rc
