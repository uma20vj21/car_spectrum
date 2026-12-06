/// DPX-770MD names from the official manual, pages 40-41.
enum EqualizerMode {
  flat,
  user;

  bool get isFlat => this == flat;
}

enum SpeAnaMode {
  crossWave('Cross Wave', 'クロスウエーブ'),
  blueCurtain('Blue Curtain', 'ブルーカーテン'),
  peakHold('Peak Hold', 'ピークホールド'),
  boomerang('Boomerang', 'ブーメラン'),
  plasma('Plasma', 'プラズマ'),
  custom('B / WH', '青と白を個別設定');

  const SpeAnaMode(this.displayName, this.description);
  final String displayName;
  final String description;
}
