# Supply the AppKit dependency hook with an analysis sysroot for CM0 BSP 0.1.0.
cmake_minimum_required(VERSION 3.21)
if(NOT CPACK_GENERATOR STREQUAL "DEB")
    return()
endif()

set(_db "${CPACK_LILYGO_DEBIAN_SYSROOT}/var/lib/dpkg")
file(GLOB _ownership_lists LIST_DIRECTORIES false "${_db}/info/*.list")
if(_ownership_lists)
    return() # The AppKit hook can use the selected SDK's own database.
endif()
if(EXISTS "${_db}/status")
    file(SHA256 "${_db}/status" _status_hash)
endif()
if(NOT _status_hash STREQUAL "9bc2ecc9b9fc11845328fd0e6d65fae2473d56887e4317f3d8be951ad09dd33f")
    message(FATAL_ERROR "This CM0 sysroot needs matching dpkg ownership and ABI metadata in ${_db}/info")
endif()

set(_cache "${CPACK_SYSTEM_INFO_CM0_DEB_CACHE}")
file(SHA256 "${CMAKE_CURRENT_LIST_FILE}" _recipe_hash)
set(CPACK_LILYGO_DEBIAN_SYSROOT "${_cache}/sysroot-${_recipe_hash}")
file(MAKE_DIRECTORY "${_cache}/archives")
file(LOCK "${_cache}/prepare.lock" TIMEOUT 900)
if(IS_DIRECTORY "${CPACK_LILYGO_DEBIAN_SYSROOT}")
    file(LOCK "${_cache}/prepare.lock" RELEASE)
    return()
endif()

find_program(_dpkg_deb dpkg-deb REQUIRED)
set(_stage "${_cache}/sysroot.extracting")
file(REMOVE_RECURSE "${_stage}")
set(_db "${_stage}/var/lib/dpkg")
file(MAKE_DIRECTORY "${_db}/info")

function(_cm0_runtime mirror path sha256)
    get_filename_component(_name "${path}" NAME)
    set(_archive "${_cache}/archives/${_name}")
    message(STATUS "Preparing CM0 dependency metadata for ${_name}")
    file(DOWNLOAD "${mirror}/${path}" "${_archive}" EXPECTED_HASH "SHA256=${sha256}"
        TLS_VERIFY ON TIMEOUT 180 INACTIVITY_TIMEOUT 60)

    # --vextract reports the target paths that dpkg would record on installation.
    execute_process(COMMAND "${_dpkg_deb}" --vextract "${_archive}" "${_stage}"
        OUTPUT_VARIABLE _paths COMMAND_ERROR_IS_FATAL ANY)
    set(_control "${_stage}/DEBIAN")
    execute_process(COMMAND "${_dpkg_deb}" --control "${_archive}" "${_control}"
        COMMAND_ERROR_IS_FATAL ANY)
    string(REGEX REPLACE "_.*" "" _package "${_name}")
    set(_info "${_db}/info/${_package}:arm64") # All pinned packages are Multi-Arch: same.
    string(REGEX REPLACE "(^|\n)\\./" "\\1/" _paths "${_paths}")
    file(WRITE "${_info}.list" "${_paths}")
    foreach(_field IN ITEMS symbols shlibs)
        if(EXISTS "${_control}/${_field}")
            file(COPY_FILE "${_control}/${_field}" "${_info}.${_field}")
        endif()
    endforeach()
    file(READ "${_control}/control" _record)
    string(STRIP "${_record}" _record)
    file(APPEND "${_db}/status" "${_record}\nStatus: install ok installed\n\n")
    file(REMOVE_RECURSE "${_control}")
endfunction()

set(_debian "https://snapshot.debian.org/archive/debian/20260820T000000Z/pool/main")
set(_pi "https://archive.raspberrypi.com/debian/pool/main")
_cm0_runtime("${_debian}" "b/brotli/libbrotli1_1.1.0-2+b7_arm64.deb"
    10270398c4842e71c72b4081fa1761728b3225d6c8dce7c58d5baafe58a5e18f)
_cm0_runtime("${_debian}" "j/json-c/libjson-c5_0.18+ds-1_arm64.deb"
    f631829107005b15c2ca5c48ac74bc2df437c7eb608756eb865b147985f7bb45)
_cm0_runtime("${_debian}" "b/bzip2/libbz2-1.0_1.0.8-6_arm64.deb"
    3537fe4fc577a60c8a9568873cd577db7ebc135eb8bb1825f18caf8972d9d2f2)
_cm0_runtime("${_pi}" "g/glibc/libc6_2.41-12+rpt1+deb13u3_arm64.deb"
    6f23ea0769d9545710f7d690fd26d47539d2729b74a413704790f93483425656)
_cm0_runtime("${_pi}" "libd/libdrm/libdrm2_2.4.134-3~bpo13+1+rpt1_arm64.deb"
    6da374f816e1674069d734364eefa2eec435518a76fd2e3989ab6d58c390d0d6)
_cm0_runtime("${_debian}" "g/gcc-14/libgcc-s1_14.2.0-19_arm64.deb"
    1108bc87879833d6d9a145f22a4a15cddb34e065b4b5f4b97bee586adbac2851)
_cm0_runtime("${_debian}" "libp/libpng1.6/libpng16-16t64_1.6.48-1+deb13u5_arm64.deb"
    11096ad43504ca24e8044bcc89e922d932a2812ff25568613b28d22235190ba5)
_cm0_runtime("${_debian}" "g/gcc-14/libstdc++6_14.2.0-19_arm64.deb"
    6669b0c52a2e7c6af9adfdabce3ff6e286065cdfbc7b85280862b5f799daebee)
_cm0_runtime("${_debian}" "z/zlib/zlib1g_1.3.dfsg+really1.3.1-1+b1_arm64.deb"
    209aa5cf671e97b9eb0410844fa6df4cae2e75b0c72e7802ab6c8ece13e6ddef)

file(WRITE "${_db}/arch" "arm64\n")
file(WRITE "${_db}/info/format" "1\n")
file(RENAME "${_stage}" "${CPACK_LILYGO_DEBIAN_SYSROOT}")
file(LOCK "${_cache}/prepare.lock" RELEASE)
