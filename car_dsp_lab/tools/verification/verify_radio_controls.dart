import 'dart:convert';
import 'dart:io';
import '../../src/car_dsp_lab/views/spectrum/lib/controllers/radio_script.dart';

// Emit the actual shipping JS for the offline DOM contract check.
void main() {
  final directory = Directory('reports/radio_text')..createSync(recursive: true);
  File('${directory.path}/player_scripts.json').writeAsStringSync(jsonEncode({
    'read': RadioScript.read(null),
    'toggle': RadioScript.read('toggle'),
  }));
}
