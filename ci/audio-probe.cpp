/* SPDX-License-Identifier: GPL-2.0-or-later */
#include <TargetConditionals.h>
#include "devices/DeviceManager.h"
#include "plugin/PluginManager.h"

#if !TARGET_OS_IOS || TARGET_OS_SIMULATOR || TARGET_OS_MACCATALYST || !defined(__arm64__)
#  error Expected physical arm64 iPadOS
#endif

int main()
{
  aud::PluginManager::loadPlugins();
  return aud::DeviceManager::getDefaultDeviceFactory() ? 0 : 1;
}
