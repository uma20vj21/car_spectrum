import 'dart:async';
import 'dart:convert';
import 'dart:io';

import '../models/radio_station.dart';
import 'lab_controller.dart';

/// Official directories are fetched remotely; DIRECT FM stations are local config.
class RadioCatalog {
  RadioCatalog({this.fetch, this.fetchCommunity});
  final Future<String> Function(int)? fetch;
  final Future<String> Function()? fetchCommunity;
  String? _community;
  List<RadioStation>? _direct;
  final _cache = <int, List<RadioStation>>{};
  Future<List<RadioStation>> load(int region, {bool refresh = false}) async {
    if (region < 1 || region > 47) throw ArgumentError('地域が不正です');
    if (!refresh && _cache.containsKey(region)) return _cache[region]!;
    final source =
        await (fetch?.call(region) ??
            _download('https://radiko.jp/v3/station/list/JP$region.xml'));
    final stations = RadioStation.parse(source);
    if (stations.isEmpty) throw StateError('放送局一覧を取得できませんでした');
    _cache[region] = stations;
    return stations;
  }

  Future<List<RadioStation>> loadCommunity(
    int region, {
    bool refresh = false,
  }) async {
    if (region < 1 || region > 47) throw ArgumentError('地域が不正です');
    if (refresh || _community == null) {
      _community =
          await (fetchCommunity?.call() ??
              _download('https://www.jcbasimul.com/'));
    }
    return RadioStation.parseCommunity(_community!, region);
  }

  Future<List<RadioStation>> loadDirect({bool refresh = false}) async {
    if (!refresh && _direct != null) return _direct!;
    final file = File(
      '${LabController.findRoot()}/backups/direct_fm_stations.json',
    );
    if (!file.existsSync()) return [];
    final parsed = RadioStation.parseDirect(await file.readAsString())
        .where((s) => s.id != 'direct_demo' && s.id != 'sample_fm')
        .toList();
    _direct = parsed;
    return parsed;
  }

  Future<String> _download(String url) async {
    final client = HttpClient()
      ..connectionTimeout = const Duration(seconds: 10);
    try {
      final request = await client.getUrl(Uri.parse(url));
      final response = await request.close().timeout(
        const Duration(seconds: 10),
      );
      if (response.statusCode != 200) {
        throw HttpException('放送局一覧: ${response.statusCode}');
      }
      var bytes = 0;
      final chunks = <int>[];
      await for (final chunk in response.timeout(const Duration(seconds: 10))) {
        bytes += chunk.length;
        if (bytes > 2000000) throw const FormatException('放送局一覧が大きすぎます');
        chunks.addAll(chunk);
      }
      return utf8.decode(chunks);
    } finally {
      client.close(force: true);
    }
  }
}
