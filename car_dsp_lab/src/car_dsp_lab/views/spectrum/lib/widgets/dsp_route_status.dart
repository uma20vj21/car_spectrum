import 'package:flutter/material.dart';

/// Shows the measured route, so an ordinary AVD is never mistaken for the OS DSP.
class DspRouteStatus extends StatelessWidget {
  const DspRouteStatus({super.key, required this.status, this.version});
  final Map status;
  final String? version;
  @override
  Widget build(BuildContext context) {
    final warning =
        status['installed'] != true || status['route_unconfirmed'] == true;
    final label = status['installed'] != true
        ? '通常環境 · 共通DSP未導入'
        : status['enabled'] == false
        ? '共通DSP OFF'
        : status['route_unconfirmed'] == true
        ? '共通DSP · 出力経路を確認'
        : status['processing'] == true
        ? '共通DSP · 適用中'
        : '共通DSP · 再生待ち';
    return Tooltip(
      message:
          '${status['message'] ?? ''}${version == null ? '' : ' / v$version'}',
      child: SizedBox(
        height: 18,
        child: Text(
          '$label${version == null ? '' : '  /  $version'}',
          maxLines: 1,
          style: TextStyle(
            fontSize: 10,
            color: warning ? const Color(0xFFFFAB70) : const Color(0xFF69DDE5),
          ),
        ),
      ),
    );
  }
}
