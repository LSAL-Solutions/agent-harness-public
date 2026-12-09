# The phone, tablet and Mac apps

The same Flutter code builds the web site, an Android app, an iPhone/iPad app and a
Mac app. The apps get real native scrolling and keyboards, work offline on the
bundled guide, and sync with the study server at home.

| | Builds on | Installs by |
|---|---|---|
| Android | any computer with the Android SDK | copying the APK to the phone |
| iPhone / iPad | a Mac with Xcode | Xcode (your own devices) or TestFlight |
| Mac | a Mac with Xcode | dragging the app into Applications |

## Set up a Mac once

1. **Xcode** from the App Store. Then, in Terminal:
   ```sh
   sudo xcode-select --switch /Applications/Xcode.app/Contents/Developer
   sudo xcodebuild -runFirstLaunch
   xcodebuild -downloadPlatform iOS        # the iPhone/iPad simulator
   ```
2. **Flutter** 3.47 (the version CI uses): `brew install --cask flutter`, or the
   download at https://docs.flutter.dev/get-started/install/macos. Check with
   `flutter --version` and `flutter doctor`.
   The Xcode projects use Swift Package Manager, so CocoaPods isn't needed.
3. **Android Studio** (only for the Android emulator): install it, open
   *More Actions → Virtual Device Manager*, and create a Pixel device.
4. The code:
   ```sh
   git clone https://github.com/LSAL-Solutions/axis-study.git
   cd axis-study
   flutter pub get
   ```

## Which study server the app talks to

The apps look for the study server at `https://app.axis-learning.app` (`StudyApi.hostedOrigin`; the apex, `axis-learning.app`,
is the landing page and has no API). Point a build elsewhere,
at lab (`https://lab.axis-learning.app`) or a server you run (`backend/`, `python -m axis.server`; docs/ACCOUNTS.md has
its settings), by adding `--dart-define=AXIS_API=…` to the run commands below (shown with each); the App Store build
names the app's own host (docs/APP_STORE.md). The apps can't get past Cloudflare Access, so a host behind it won't
answer them. A grown-up can also change it in the app: **Grown-ups → the server card → Change** (plain http works only
for a server on the local network).

### With accounts

When the server has accounts (docs/ACCOUNTS.md), a new device first asks who it's
for. **I'm the student** pairs it with a code a grown-up makes in *Family & devices*;
**I'm a grown-up** signs in with Auth0 in the system browser (the Auth0 application
needs the app's callback URLs, see docs/ACCOUNTS.md). Android builds need the
Auth0 domain at build time: add `auth0Domain=your-tenant.us.auth0.com` to
`android/local.properties` (git-ignored) or set `AUTH0_DOMAIN` before building.
The Mac app keeps the sign-in in the Keychain, which needs the app signed with your
Team (*Runner → Signing & Capabilities*, as for the iPhone).

### Try it with the example guides

The `study-guide` skill's examples (fractions with a number line, chart and grid;
U.S. regions with maps; spelling read aloud) make a good test week. Add them to a test
household as a grown-up (`PUT /api/guides/<id>` with each `guide.json`, or **Add a guide** in the app), then run
the app pointed at that server (below): the grown-ups' week planner shows the three guides; **Add a guide** opens the
builder.

## Run in the iPhone / iPad simulator

```sh
open -a Simulator                          # boots the last-used iPhone
flutter devices                            # lists it, e.g. "iPhone 17 (mobile) • 5A1C…"
flutter run -d "iPhone 17"                 # use the name from the list
flutter run -d "iPhone 17" --dart-define=AXIS_API=http://localhost:5186   # with the Mac's server
```

The simulator shares the Mac's network, so `localhost` is the Mac. Pick another
device under *File → Open Simulator* (an iPad shows the side-rail layout). While it
runs, press `r` to reload after a code change, `R` to restart, `q` to quit.

**Scanning pages.** *Add from photos* offers **Scan pages** first on a phone or a tablet: the camera finds the
page, straightens and crops it, and takes the pages of a guide (six at most) in one go (iOS: the system document
camera; Android: Google's ML Kit scanner, which needs Google Play services; `cunning_document_scanner`,
`lib/data/services/page_scanner.dart`). The simulator and the emulator have no real camera, so there *Choose photos*
is the way in (drag a picture onto the Simulator window to put it in Photos). The web and the Mac app have no
scanner and show only photos. Scans are kept in the plugin's cache only until they have been read, then cleared.

## Run the Mac app

```sh
flutter run -d macos
flutter run -d macos --dart-define=AXIS_API=http://localhost:5186
```

## Run in the Android emulator

```sh
flutter emulators                          # lists the devices made in Android Studio
flutter emulators --launch <id>
flutter run -d emulator-5554 --dart-define=AXIS_API=http://[internal]
```

Inside the emulator the Mac is `[internal]`, not `localhost`.

## Install on real devices

The build number is the commit count (`scripts/build_apps.sh`), so a newer build
always installs over an older one.

### iPhone / iPad

1. `open ios/Runner.xcworkspace`, select **Runner → Signing & Capabilities**, tick
   *Automatically manage signing* and choose your **Team** (sign in with your Apple ID
   under *Xcode → Settings → Accounts*). If Xcode says the bundle id is taken, change
   `world.axis.axisStudy` to something of your own.
2. Plug the iPhone in, trust the Mac, and turn on **Settings → Privacy & Security →
   Developer Mode** on the phone.
3. `flutter run --release -d "<the iPhone's name>"`
4. The first time, the phone asks to allow the app on the local network: tap *Allow*
   (that's how it reaches the study server).

With a free Apple ID the app stops opening after 7 days; run step 3 again to renew.
The paid Apple Developer Program ($99/year) gives TestFlight builds instead
(`scripts/build_apps.sh ios`, then upload with Xcode's Organizer or Transporter),
which family members install from the TestFlight app and which last 90 days.

### Android

1. Make a signing key once, and keep it (and its passwords) somewhere safe; every
   update must be signed with it:
   ```sh
   keytool -genkey -v -keystore ~/axis-upload.jks -keyalg RSA -keysize 2048 -validity 10000 -alias upload
   ```
2. Create `android/key.properties` (git-ignored, never commit it):
   ```properties
   storePassword=<the keystore password>
   keyPassword=<the key password>
   keyAlias=upload
   storeFile=/Users/<you>/axis-upload.jks
   ```
3. `scripts/build_apps.sh android`
4. Copy `build/app/outputs/flutter-apk/app-release.apk` to the phone and open it
   (allow *Install unknown apps* for the Files app when asked), or with the phone
   plugged in and USB debugging on: `adb install -r build/app/outputs/flutter-apk/app-release.apk`.

If the phone uses **Settings → Private DNS** with a provider hostname, it can't find
`axis.home`; set the server's IP address in Grown-ups → Study server instead.

### Mac

`scripts/build_apps.sh macos`, then drag
`build/macos/Build/Products/Release/Axis Learning.app` into Applications. On the Mac
that built it, it opens normally. To hand it to another Mac without Gatekeeper
warnings it needs a Developer ID signature and notarization (paid program); an Apple
Silicon Mac can also run the iPad app from TestFlight instead.

## App icons

Every platform's icons are drawn from the brand mark (a point plotted on an axis,
Build's indigo and coral: `PlotMarkPainter` in `lib/ui/core/widgets/brand.dart`) into
`assets/icon/` and `web/icons/`, then copied into each platform by
`flutter_launcher_icons.yaml`. After changing the mark:

```sh
flutter test tool/brand/icons_test.dart              # redraws assets/icon/*.png, web/icons, web/favicon.png
flutter test tool/brand/logo_sheet_test.dart         # build/brand/logo-sheet.png: the mark for each study style
dart run flutter_launcher_icons
git checkout ios/Runner.xcodeproj/project.pbxproj android/app/src/main/res/values/colors.xml   # the generator mis-edits these
```
