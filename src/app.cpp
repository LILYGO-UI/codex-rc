#include "app.hpp"
#include "app_identity.h"
#include "pages/remote/remote_view.hpp"
#include <memory>
namespace {
std::unique_ptr<codex_rc::RemoteVM> model;
std::unique_ptr<codex_rc::RemoteView> view;
void app_open(const cm0_app_context_t *context)
{
    model = std::make_unique<codex_rc::RemoteVM>();
    view  = std::make_unique<codex_rc::RemoteView>(*model);
    view->create(context->root);
}
void app_close()
{
    view.reset();
    model.reset();
}
const cm0_app_descriptor_t descriptor{CM0_APP_API_VERSION, sizeof(cm0_app_descriptor_t), CODEX_RC_APP_ID,
                                      app_open, app_close};
}  // namespace
extern "C" const cm0_app_descriptor_t *cm0_app_get_descriptor()
{
    return &descriptor;
}
