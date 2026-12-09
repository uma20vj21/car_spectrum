/// Display identities only; selecting an image never selects an audio EQ model.
abstract final class DeckImage {
  static const pygame770 = 'dpx770_pygame';
  static const names = {
    'dpx770': 'DPX-770MD',
    pygame770: 'DPX-770MD(仮)',
    'dpx9000': 'DPX-9000MJ',
    'dpx910': 'DPX-910MD',
  };
  static const embeddedModels = {pygame770, 'dpx9000', 'dpx910'};
  static const modes9000 = [
    'Atlas',
    'Peak Hold',
    'Heart Flash',
    'Illusion',
    'Aquamarine',
    'Dragon',
    "Spider’s Net",
    'Thunder',
    'Circle Beams',
    'Dimension Room',
    'Drumming',
    'Dynamics',
    'Driving',
  ];
  static const modes910 = [
    'Peak Hold',
    'Jump Up',
    'Block Falls',
    'Rocket',
    'Blizzard',
    'Half Reverse',
    'Kiss',
    'Rain Drop',
    'Dancing',
    'EQ Curve',
  ];

  static String topKey(String model) => switch (model) {
    'dpx9000' => 'top_9000',
    'dpx910' => 'top_910',
    _ => 'top_mode',
  };
  static List<String> topModes(String model) => switch (model) {
    'dpx9000' => const ['track', 'character', 'clock'],
    'dpx910' => const ['track', 'clock'],
    _ => const ['track', 'dolphin', 'clock'],
  };
  static String modeName(Map display, String fallback) {
    final model = display['model'];
    if (model == 'dpx9000') {
      return modes9000[(display['analyzer_9000'] as int? ?? 1).clamp(0, 12)];
    }
    if (model == 'dpx910') {
      return modes910[(display['analyzer_910'] as int? ?? 0).clamp(0, 9)];
    }
    return fallback;
  }
}
