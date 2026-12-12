/**
 * Note: When using the Node.JS APIs, the config file
 * doesn't apply. Instead, pass options directly to the APIs.
 *
 * All configuration options: https://remotion.dev/docs/config
 */

import { Config } from "@remotion/cli/config";

Config.setRspack(false);
Config.setVideoImageFormat("jpeg");
Config.setOverwriteOutput(true);
Config.setDefaultPremountInSeconds(2);

// Rebuild the Studio bundle so the Unicode-path compatibility fix is applied.
Config.setCachingEnabled(false);

// Keep local Studio extensions visible after dependency patches.
Config.overrideWebpackConfig((config) => ({...config, cache: false, snapshot: {...config.snapshot, managedPaths: []}}));
