import 'dart:async';

import 'package:flutter/material.dart';

/// Repeat a held volume key; lifecycle changes must never leave it running.
class RepeatPress extends StatefulWidget {
  const RepeatPress({
    super.key,
    required this.child,
    required this.start,
    required this.repeat,
  });
  final Widget child;
  final VoidCallback? start, repeat;

  @override
  State<RepeatPress> createState() => _RepeatPressState();
}

class _RepeatPressState extends State<RepeatPress> with WidgetsBindingObserver {
  Timer? _timer;
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  void _stop() {
    _timer?.cancel();
    _timer = null;
  }

  void _start(LongPressStartDetails _) {
    _stop();
    widget.start?.call();
    _timer = Timer.periodic(const Duration(milliseconds: 300), (_) {
      widget.repeat?.call();
    });
  }

  @override
  void didUpdateWidget(covariant RepeatPress oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.start == null || widget.repeat == null) _stop();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state != AppLifecycleState.resumed) _stop();
  }

  @override
  void dispose() {
    _stop();
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => widget.repeat == null
      ? widget.child
      : GestureDetector(
          onLongPressStart: widget.start != null && widget.repeat != null
              ? _start
              : null,
          onLongPressEnd: (_) => _stop(),
          onLongPressCancel: _stop,
          child: widget.child,
        );
}
