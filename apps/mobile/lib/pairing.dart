/// Credentials and samples are bound to the same HTTPS server and device.
class TrackerPairing {
  final Uri base;
  final String token;

  TrackerPairing(String server, String deviceToken)
      : base = httpsServer(server), token = deviceToken.trim();

  bool acceptsPending(TrackerPairing? stored, int count) =>
      count == 0 || (stored?.base == base && stored?.token == token);

  Map<String, String> toJson() => {'server': base.toString(), 'token': token};
}

Uri httpsServer(String value) {
  final uri = Uri.tryParse(value.trim().replaceFirst(RegExp(r'/+$'), ''));
  if (uri == null || uri.scheme != 'https' || uri.host.isEmpty ||
      uri.userInfo.isNotEmpty || uri.hasQuery || uri.hasFragment) {
    throw const FormatException('Enter a valid HTTPS API URL.');
  }
  return uri;
}

Uri apiEndpoint(Uri base, String path) => Uri.parse('$base/api/v1$path');
