import 'package:flutter_test/flutter_test.dart';
import 'package:geopulse/pairing.dart';

void main() {
  test('Buffered points can only use the original HTTPS pairing', () {
    final stored = TrackerPairing('https://fleet.example/', 'device-a');
    expect(TrackerPairing('https://fleet.example', 'device-a').acceptsPending(stored, 1), isTrue);
    expect(TrackerPairing('https://fleet.example', 'device-b').acceptsPending(stored, 1), isFalse);
    expect(TrackerPairing('https://other.example', 'device-a').acceptsPending(stored, 1), isFalse);
    expect(stored.acceptsPending(null, 1), isFalse);
    expect(stored.acceptsPending(null, 0), isTrue);
  });

  test('Credential URLs require HTTPS without embedded credentials or query', () {
    for (final url in ['http://fleet.example', 'https://host@fleet.example', 'https://fleet.example/?x=1']) {
      expect(() => httpsServer(url), throwsFormatException);
    }
  });
}
