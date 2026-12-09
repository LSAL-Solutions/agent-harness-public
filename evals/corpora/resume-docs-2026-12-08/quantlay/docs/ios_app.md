# The phone app (iOS)

Quantlay's Flutter app builds for iOS from the same code as the site. The iOS project is `ios/`; what the app reads is
set at build time by `QUANTLAY_SITE` (`lib/platform/quantlay_config.dart`), since an app has no page address to read
from:

| Config | Site | Data |
| --- | --- | --- |
| `config/ios-dev.json` | `http://[internal]` | the development server on spark2, which relays lab |
| `config/ios-prod.json` | `https://quantlay.world` | production |

Lab itself is behind Cloudflare Access, so an app cannot read it directly; the dev server is the way to lab's data.
A build with no `QUANTLAY_SITE` (Xcode's Run on its own, before the script has set it) reads production's: an app
with no site would read nothing. Every request the app makes resolves against that site (`QuantlayConfig.origin`);
a web build keeps its page's own origin.

## Setting up a Mac

1. **Xcode**: install it from the App Store, open it once to accept the licence, then add an iOS simulator under
   Xcode > Settings > Components. Point the command line tools at it: `sudo xcode-select -s /Applications/Xcode.app`.
2. **CocoaPods**: `brew install cocoapods` (Homebrew from https://brew.sh first, if the Mac has none).
3. **Flutter 3.47.x** (the version the repository is built with):
   ```
   git clone https://github.com/flutter/flutter.git -b stable ~/flutter
   cd ~/flutter && git checkout 3.47.4
   echo 'export PATH="$HOME/flutter/bin:$PATH"' >> ~/.zshrc && source ~/.zshrc
   flutter doctor
   ```
   `flutter doctor` should show Xcode and CocoaPods ticked; the Android lines can be ignored.
4. **The code**: `git clone https://github.com/LSAL-Solutions/quantlay.git ~/quantlay`.

## Running it

```
cd ~/quantlay
scripts/ios_simulator.sh          # the dev server's data; the Mac must be on the same network as spark2
scripts/ios_simulator.sh prod     # production's
SIMULATOR="iPhone 18 Pro Max" scripts/ios_simulator.sh
```

The script boots the iPhone 18 Pro (else the newest iPhone the Mac has, or the one named), opens Simulator, and runs the app in debug, so `r`
in the terminal hot-reloads and `R` restarts. The debug build carries the same dev tools as the dev site (the theme
menu's dev states).

## Not yet native

- **Sign-in**: the site signs in through its own session cookies and Auth0's web login; the app needs a native
  sign-in before accounts work.
- **Chat voice and image picking**: their web implementations have native stand-ins that do nothing yet.
- **App Store**: the bundle id is `world.quantlay.quantlay` and the icon is Flutter's default; both are set before a
  release build.
