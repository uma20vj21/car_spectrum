import 'package:xml/xml.dart';

import 'dart:convert';

import 'music_service.dart';

const prefectures = [
  '北海道',
  '青森県',
  '岩手県',
  '宮城県',
  '秋田県',
  '山形県',
  '福島県',
  '茨城県',
  '栃木県',
  '群馬県',
  '埼玉県',
  '千葉県',
  '東京都',
  '神奈川県',
  '新潟県',
  '富山県',
  '石川県',
  '福井県',
  '山梨県',
  '長野県',
  '岐阜県',
  '静岡県',
  '愛知県',
  '三重県',
  '滋賀県',
  '京都府',
  '大阪府',
  '兵庫県',
  '奈良県',
  '和歌山県',
  '鳥取県',
  '島根県',
  '岡山県',
  '広島県',
  '山口県',
  '徳島県',
  '香川県',
  '愛媛県',
  '高知県',
  '福岡県',
  '佐賀県',
  '長崎県',
  '熊本県',
  '大分県',
  '宮崎県',
  '鹿児島県',
  '沖縄県',
];

class RadioStation {
  const RadioStation(
    this.id,
    this.name,
    this.band, {
    this.service = MusicService.radio,
    this.directStreamUrl,
  });
  final String id, name, band;
  final MusicService service;
  final String? directStreamUrl;
  String get url => service == MusicService.community
      ? 'https://www.jcbasimul.com/$id'
      : service == MusicService.direct && directStreamUrl != null
      ? directStreamUrl!
      : 'https://radiko.jp/#!/live/$id';

  /// Read only the public directory rendered by JCBA, not private stream URLs.
  static List<RadioStation> parseCommunity(String html, int region) {
    final match = RegExp(
      r'<script[^>]*id="__NEXT_DATA__"[^>]*>([\s\S]*?)</script>',
    ).firstMatch(html);
    if (match == null) throw const FormatException('JCBAの一覧形式が変更されています');
    final data = jsonDecode(match.group(1)!);
    final groups = data['props']?['pageProps']?['stations'];
    if (groups is! List) throw const FormatException('JCBAの局一覧がありません');
    final result = <String, RadioStation>{};
    for (final group in groups) {
      for (final entry in group['list'] as List) {
        if (entry['prefecture'] != prefectures[region - 1] ||
            entry['browserPlayer'] != true) {
          continue;
        }
        final id = entry['id'], name = entry['name'];
        if (id is! String ||
            name is! String ||
            name.trim().isEmpty ||
            !RegExp(r'^[a-z0-9_-]{1,80}$').hasMatch(id)) {
          continue;
        }
        result[id] = RadioStation(
          id,
          name.trim(),
          'FM',
          service: MusicService.community,
        );
      }
    }
    return result.values.toList();
  }

  // The broadcast-family group is independent of the distribution medium.
  // AM-family services may also broadcast wide FM; no RF frequency is invented.
  static const am = {
    'HBC',
    'STV',
    'RAB',
    'IBC',
    'TBC',
    'ABS',
    'YBC',
    'RFC',
    'IBS',
    'CRT',
    'TBS',
    'QRR',
    'LFR',
    'RF',
    'JORF',
    'BSN',
    'KNB',
    'MRO',
    'FBC',
    'YBS',
    'SBC',
    'GBS',
    'SBS',
    'CBC',
    'TOKAIRADIO',
    'KBS',
    'ABC',
    'MBS',
    'OBC',
    'CRK',
    'WBS',
    'BSS',
    'RSK',
    'RCC',
    'KRY',
    'JRT',
    'RNC',
    'RNB',
    'RKC',
    'RKB',
    'KBC',
    'NBC',
    'RKK',
    'OBS',
    'MRT',
    'MBC',
    'RBC',
    'ROK',
  };
  static List<RadioStation> parse(String source) {
    final stations = <String, RadioStation>{};
    for (final element in XmlDocument.parse(
      source,
    ).findAllElements('station')) {
      final id = element.getElement('id')?.innerText.trim() ?? '';
      final name = element.getElement('name')?.innerText.trim() ?? '';
      if (!RegExp(r'^[A-Z0-9_-]{1,32}$').hasMatch(id) || name.isEmpty) continue;
      // Shortwave-only NIKKEI has no FM/AM slot in this deck.
      if (id == 'RN1' || id == 'RN2') continue;
      final band =
          am.contains(id) ||
              (name.contains('NHK') &&
                  !name.contains('FM') &&
                  !name.contains('ＦＭ'))
          ? 'AM'
          : 'FM';
      stations[id] = RadioStation(id, name, band);
    }
    return stations.values.toList();
  }

  static List<RadioStation> parseDirect(String source) {
    final parsed = jsonDecode(source);
    if (parsed is! List) {
      throw const FormatException('ダイレクトFMの設定形式が不正です');
    }
    final stations = <String, RadioStation>{};
    for (final row in parsed) {
      if (row is! Map) continue;
      final id = row['id'];
      final name = row['name'];
      final url = row['stream_url'];
      final band = row['band'] == 'AM' ? 'AM' : 'FM';
      if (id is! String ||
          name is! String ||
          url is! String ||
          !RegExp(r'^[a-z0-9_-]{1,80}$').hasMatch(id) ||
          name.trim().isEmpty) {
        continue;
      }
      final uri = Uri.tryParse(url);
      if (uri == null ||
          !['http', 'https'].contains(uri.scheme) ||
          uri.host.isEmpty ||
          uri.host == 'example.com' ||
          uri.userInfo.isNotEmpty ||
          uri.fragment.isNotEmpty) {
        continue;
      }
      stations[id] = RadioStation(
        id,
        name.trim(),
        band,
        service: MusicService.direct,
        directStreamUrl: uri.toString(),
      );
    }
    return stations.values.toList();
  }
}
