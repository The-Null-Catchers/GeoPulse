# GeoPulse mobile

Use Flutter 3.47.6, matching CI. The operator view restores its HTTPS session, switches workspaces, polls the fleet and shows recent open alerts. Tracker mode requests consent and foreground OS permission before collecting. SQLite preserves original event IDs and times for deduplication. Pending points can only upload using their original HTTPS server and device credential. If an older installation has unbound pending data, those fixes stay local until explicitly deleted.

## Build and verify

From the repository root:

```sh
(cd apps/mobile && flutter create --platforms=android,ios --org org.geopulse .)
python3 scripts/mobile-bootstrap.py
cd apps/mobile
flutter pub get
flutter analyze
flutter test
flutter build apk --debug
# On macOS with Xcode, CocoaPods and the iOS SDK
flutter build ios --no-codesign
```

The pinned CI build passed analyzer, four tests and Android debug APK compilation. Bootstrap adds foreground permissions. Mobile targets need an isolated HTTPS server with a certificate that the OS trusts. The default map uses OpenStreetMap raster tiles, which can expose the viewed area to the tile provider.

## Physical-device validation

1. Connect the target and confirm it appears in `flutter devices`. Install the build with `flutter run -d DEVICE_ID --dart-define=API_URL=https://YOUR_TEST_HOST`. Use a dedicated test host, synthetic test workspace and mock locations.
2. Sign in with memberships in two workspaces. Switch between them and confirm the devices and alerts switch together. Relaunch while online and confirm session recovery. Switch off networking and verify retry status. Confirm sign-out clears the fleet.
3. Provision a test device in the web console and paste its once-issued token in Tracker. Deny the native location prompt first and check that tracking stays off. Grant foreground permission in OS settings and explicitly approve collection again.
4. With a platform test mock-location provider, feed positions at least 10 m apart. Turn off networking and feed more positions. Check the pending count. Restore networking while tracking remains enabled and verify the acknowledgement count and stored UUIDs/timestamps through the history API.
5. Stop tracking and verify the count stays unchanged when feeding new mock positions. Start again, queue a position offline, stop tracking and change the endpoint or token. Verify the app rejects the changed pairing while data is pending. Restore the original pairing and acknowledge the queue, or use the explicit deletion control.
6. Repeat while foregrounding, locking and force-stopping the app. Confirm that background collection ceases and restart requires consent again. Rotate or disable the token from the web and confirm the client stops on rejection.

Operator polling runs every five seconds. A rejected batch remains queued with status feedback. Server-filtered fixes are reported separately from acknowledged inserts and duplicates. Location queue encryption, physical Android/iOS lifecycle tests, iOS unsigned build evidence and background tracking remain separate milestones.
