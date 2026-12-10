cmake_minimum_required(VERSION 3.21)

include(cmake/LpmMetadata.cmake)
project(${LILYGO_UI_CMAKE_PROJECT_NAME} LANGUAGES C CXX)

include(GNUInstallDirs)
include(CTest)
# Match the 50 Hz panel in LVGL, the statically linked SDK, and this application.
if(NOT LILYGO_UI_PLATFORM STREQUAL "k230")
    add_compile_definitions(LV_DEF_REFR_PERIOD=20)
endif()
find_package(LilyGoUI CONFIG REQUIRED)

configure_file(
    cmake/app_identity.h.in
    ${CMAKE_CURRENT_BINARY_DIR}/generated/app_identity.h
    @ONLY)

find_path(CODEX_RC_JSON_INCLUDE NAMES json-c/json.h REQUIRED)
find_library(CODEX_RC_JSON_LIBRARY NAMES json-c REQUIRED)
add_library(codex_rc_core STATIC src/remote/link.cpp src/remote/model.cpp)
target_include_directories(codex_rc_core PUBLIC src)
target_include_directories(codex_rc_core SYSTEM PRIVATE "${CODEX_RC_JSON_INCLUDE}")
target_compile_features(codex_rc_core PUBLIC cxx_std_17)
target_compile_options(codex_rc_core PRIVATE -Wall -Wextra -Wpedantic)
target_link_libraries(codex_rc_core PRIVATE "${CODEX_RC_JSON_LIBRARY}")
if(CM0_SIMULATOR)
    target_compile_definitions(codex_rc_core PRIVATE CODEX_RC_SIMULATOR CODEX_RC_PAIR_HELPER="${CMAKE_CURRENT_SOURCE_DIR}/host/lan_device.py")
else()
    target_compile_definitions(codex_rc_core PRIVATE CODEX_RC_PAIR_HELPER="${CMAKE_INSTALL_FULL_LIBEXECDIR}/${LILYGO_UI_PACKAGE_NAME}/lan_device.py")
endif()

add_library(codex_rc_ui STATIC src/app.cpp src/components/components.cpp
    src/pages/remote/remote_view.cpp src/pages/remote/remote_vm.cpp src/pages/remote/pair_code_input.cpp)
target_include_directories(codex_rc_ui PRIVATE ${CMAKE_CURRENT_BINARY_DIR}/generated)
target_compile_options(codex_rc_ui PRIVATE -Wall -Wextra -Wpedantic)
target_link_libraries(codex_rc_ui PUBLIC codex_rc_core LilyGoUI::Runtime)
add_executable(codex_rc src/main.cpp)
target_link_libraries(codex_rc PRIVATE codex_rc_ui)
set_target_properties(codex_rc PROPERTIES OUTPUT_NAME "${LILYGO_UI_EXECUTABLE_NAME}")

configure_file(data/launcher.json.in
    ${CMAKE_CURRENT_BINARY_DIR}/${LILYGO_UI_APP_ID}.json @ONLY)
configure_file(data/application.desktop.in
    ${CMAKE_CURRENT_BINARY_DIR}/${LILYGO_UI_APP_ID}.desktop @ONLY)
configure_file(data/application.metainfo.xml.in
    ${CMAKE_CURRENT_BINARY_DIR}/${LILYGO_UI_APP_ID}.metainfo.xml @ONLY)

install(FILES host/lan_common.py host/lan_device.py host/lan_discovery.py
    DESTINATION ${CMAKE_INSTALL_LIBEXECDIR}/${LILYGO_UI_PACKAGE_NAME} COMPONENT app)
install(TARGETS codex_rc
    RUNTIME DESTINATION ${CMAKE_INSTALL_BINDIR}
    COMPONENT app)
install(FILES ${CMAKE_CURRENT_BINARY_DIR}/${LILYGO_UI_APP_ID}.json
    DESTINATION ${CMAKE_INSTALL_DATAROOTDIR}/launcher/apps
    COMPONENT app)
lilygo_ui_install_launcher_icon(
    "${LILYGO_UI_APP_ID}"
    "${CMAKE_CURRENT_SOURCE_DIR}/${LILYGO_UI_APP_ICON}")
install(FILES ${CMAKE_CURRENT_BINARY_DIR}/${LILYGO_UI_APP_ID}.desktop
    DESTINATION ${CMAKE_INSTALL_DATAROOTDIR}/applications
    COMPONENT app)
install(FILES ${CMAKE_CURRENT_BINARY_DIR}/${LILYGO_UI_APP_ID}.metainfo.xml
    DESTINATION ${CMAKE_INSTALL_DATAROOTDIR}/metainfo
    COMPONENT app)
lilygo_ui_install_font_licenses(
    "${CMAKE_INSTALL_DATAROOTDIR}/doc/${LILYGO_UI_PACKAGE_NAME}"
    app)

if(BUILD_TESTING AND NOT CMAKE_CROSSCOMPILING)
    find_package(Python3 REQUIRED COMPONENTS Interpreter)
    add_test(NAME codex-rc-host-cli COMMAND "${Python3_EXECUTABLE}" -B
        "${CMAKE_CURRENT_SOURCE_DIR}/tests/test_host_cli.py")
    add_test(NAME codex-rc-bridge COMMAND "${Python3_EXECUTABLE}" -B
        "${CMAKE_CURRENT_SOURCE_DIR}/tests/test_bridge.py")
    add_executable(codex-rc-core-tests tests/test_core.cpp)
    target_compile_options(codex-rc-core-tests PRIVATE -UNDEBUG)
    target_link_libraries(codex-rc-core-tests PRIVATE codex_rc_core)
    add_test(NAME codex-rc-core COMMAND codex-rc-core-tests)

    add_executable(codex-rc-render tests/render_ui.cpp)
    target_compile_options(codex-rc-render PRIVATE -Wall -Wextra -Wpedantic -UNDEBUG)
    target_link_libraries(codex-rc-render PRIVATE codex_rc_ui)
    if(CM0_SIMULATOR)
        add_executable(codex-rc-pinyin-test tests/test_pinyin.cpp)
        target_compile_options(codex-rc-pinyin-test PRIVATE -Wall -Wextra -Wpedantic -UNDEBUG)
        target_link_libraries(codex-rc-pinyin-test PRIVATE codex_rc_ui)
        add_test(NAME codex-rc-pinyin COMMAND codex-rc-pinyin-test)
        set_tests_properties(codex-rc-pinyin PROPERTIES TIMEOUT 12)
        set_property(TEST codex-rc-pinyin PROPERTY ENVIRONMENT
            "SDL_VIDEODRIVER=dummy" "SDL_RENDER_DRIVER=software"
            "CODEX_RC_TEST_PAIR_PEER=${CMAKE_CURRENT_SOURCE_DIR}/tests/ui_peer.py"
            "XDG_CONFIG_HOME=${CMAKE_CURRENT_BINARY_DIR}/pinyin-test-config"
            "LILYGO_UI_PINYIN_DICTIONARY=${CMAKE_CURRENT_SOURCE_DIR}/tests/data/pinyin-v1.tsv")
    endif()
    foreach(viewport IN ITEMS portrait landscape compact)
        if(viewport STREQUAL "portrait")
            set(_width 568)
            set(_height 1232)
        elseif(viewport STREQUAL "landscape")
            set(_width 1232)
            set(_height 568)
        else()
            set(_width 320)
            set(_height 480)
        endif()
        add_test(NAME codex-rc-render-${viewport} COMMAND codex-rc-render
            ${_width} ${_height}
            ${CMAKE_CURRENT_BINARY_DIR}/codex-rc-${viewport}.ppm)
        set_tests_properties(codex-rc-render-${viewport} PROPERTIES ENVIRONMENT
            "CODEX_RC_TEST_PAIR_PEER=${CMAKE_CURRENT_SOURCE_DIR}/tests/ui_peer.py")
    endforeach()
endif()

if(LILYGO_UI_TARGET_OS STREQUAL "buildroot")
    set(CPACK_GENERATOR TGZ)
    set(CPACK_PACKAGE_FILE_NAME "${LILYGO_UI_PACKAGE_NAME}-${LILYGO_UI_VERSION}-${LILYGO_UI_PLATFORM}-${CMAKE_SYSTEM_PROCESSOR}")
    set(CPACK_INCLUDE_TOPLEVEL_DIRECTORY OFF)
else()
    set(CPACK_GENERATOR DEB)
endif()
set(CPACK_PACKAGE_NAME "${LILYGO_UI_PACKAGE_NAME}")
set(CPACK_PACKAGE_VERSION "${LILYGO_UI_VERSION}")
if(LILYGO_UI_VERSION MATCHES
   "^([0-9]+:)?([0-9]+)\\.([0-9]+)\\.([0-9]+)")
    set(CPACK_PACKAGE_VERSION_MAJOR "${CMAKE_MATCH_2}")
    set(CPACK_PACKAGE_VERSION_MINOR "${CMAKE_MATCH_3}")
    set(CPACK_PACKAGE_VERSION_PATCH "${CMAKE_MATCH_4}")
else()
    set(CPACK_PACKAGE_VERSION_MAJOR 0)
    set(CPACK_PACKAGE_VERSION_MINOR 0)
    set(CPACK_PACKAGE_VERSION_PATCH 0)
endif()
set(CPACK_PACKAGE_CONTACT "${LILYGO_UI_PACKAGE_CONTACT}")
set(CPACK_PACKAGE_VENDOR "${LILYGO_UI_PACKAGE_CONTACT}")
set(CPACK_PACKAGE_DESCRIPTION_SUMMARY "${LILYGO_UI_APP_SUMMARY}")
set(CPACK_PACKAGE_HOMEPAGE_URL "${LILYGO_UI_APP_HOMEPAGE}")
set(CPACK_DEB_COMPONENT_INSTALL ON)
set(CPACK_SET_DESTDIR ON)
set(CPACK_COMPONENTS_ALL app)
set(CPACK_DEBIAN_APP_PACKAGE_NAME "${LILYGO_UI_PACKAGE_NAME}")
set(CPACK_DEBIAN_APP_PACKAGE_CONFLICTS "lilygo-ui-agent-rc")
set(CPACK_DEBIAN_APP_PACKAGE_REPLACES "lilygo-ui-agent-rc")
set(CPACK_DEBIAN_APP_FILE_NAME DEB-DEFAULT)
set(CPACK_DEBIAN_APP_PACKAGE_DEPENDS
    "libc6, libstdc++6, libdrm2, libfreetype6, libjson-c5, python3 (>= 3.9), python3-websockets, python3-spake2, python3-zeroconf, lilygo-ui-appkit-dev (>= ${LILYGO_UI_MIN_APPKIT_VERSION})")
set(CPACK_DEBIAN_APP_PACKAGE_SUGGESTS "openssh-client, lilygo-ui-pinyin")
if(LILYGO_UI_GRAPHICS_DEBIAN_DEPENDS)
    string(APPEND CPACK_DEBIAN_APP_PACKAGE_DEPENDS
        ", ${LILYGO_UI_GRAPHICS_DEBIAN_DEPENDS}")
endif()
set(CPACK_DEBIAN_APP_PACKAGE_SECTION "utils")
if(LILYGO_UI_DEBIAN_ARCHITECTURE)
    set(CPACK_DEBIAN_PACKAGE_ARCHITECTURE
        "${LILYGO_UI_DEBIAN_ARCHITECTURE}")
elseif(CMAKE_CROSSCOMPILING AND CMAKE_SYSTEM_PROCESSOR MATCHES "^(aarch64|arm64)$")
    set(CPACK_DEBIAN_PACKAGE_ARCHITECTURE arm64)
endif()
if("DEB" IN_LIST CPACK_GENERATOR AND CMAKE_SYSTEM_NAME STREQUAL "Linux")
    if(NOT COMMAND lilygo_ui_enable_debian_dependencies)
        message(FATAL_ERROR
            "Debian packaging requires an AppKit SDK with automatic runtime dependency analysis. "
            "Update the pinned AppKit or select a compatible SDK with "
            "-DLilyGoUI_DIR=/path/to/cm0-appkit.")
    endif()
    lilygo_ui_enable_debian_dependencies()
    if(CMAKE_CROSSCOMPILING AND CM0_BSP_VERSION STREQUAL "0.1.0" AND
       CPACK_LILYGO_ARCHITECTURE STREQUAL "arm64")
        set(CPACK_SYSTEM_INFO_CM0_DEB_CACHE "${CMAKE_CURRENT_BINARY_DIR}/cm0-deb-cache")
        list(PREPEND CPACK_PRE_BUILD_SCRIPTS
            "${CMAKE_CURRENT_SOURCE_DIR}/cmake/Cm0PackageSysroot.cmake")
    endif()
endif()
include(CPack)
