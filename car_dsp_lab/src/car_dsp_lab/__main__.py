"""Entry point for pythonw: configure logging before importing audio modules."""

import logging
import os
import sys

from car_dsp_lab.common.runtime_logging import configure_logging


def main():
    if "--embedded-display" in sys.argv:
        from car_dsp_lab.controllers.embedded_worker import main as embedded_main

        return embedded_main()
    if "--reference-910" in sys.argv:
        from car_dsp_lab.controllers.dpx910_app import main as reference_main

        return reference_main([arg for arg in sys.argv[1:] if arg != "--reference-910"])
    if "--reference-9000" in sys.argv:
        from car_dsp_lab.controllers.reference_app import main as reference_main

        return reference_main([arg for arg in sys.argv[1:] if arg != "--reference-9000"])
    if "--backend" in sys.argv:
        from car_dsp_lab.controllers.backend import serve

        return serve(capture="--no-capture" not in sys.argv)
    if "--legacy" not in sys.argv:
        from car_dsp_lab.common.paths import PROJECT_ROOT

        executable = PROJECT_ROOT / "bin/windows/car_dsp_lab.exe"
        runtime = configure_logging(filename="startup_python.log")
        try:
            os.startfile(str(executable), cwd=str(executable.parent), show_cmd=1)
            return 0
        except OSError:
            logging.getLogger(__name__).exception("Native application launch failed")
            return 1
        finally:
            runtime.close()
    import tkinter as tk
    from tkinter import messagebox

    root = None
    runtime = None
    try:
        runtime = configure_logging()
        logging.info("CAR DSP LAB starting")
        from car_dsp_lab.controllers.application import ApplicationController

        root = tk.Tk()
        root.report_callback_exception = runtime.exception
        ApplicationController(root)
        root.mainloop()
        return 0
    except Exception as error:
        logging.exception("Application startup failed")
        if root is None:
            root = tk.Tk()
            root.withdraw()
        messagebox.showerror(
            "CAR DSP LAB",
            f"起動できませんでした。\n{error}\n\nlogs/app.log を確認してください。",
            parent=root,
        )
        root.destroy()
        return 1
    finally:
        if runtime is not None:
            logging.info("CAR DSP LAB exited")
            runtime.close()


if __name__ == "__main__":
    raise SystemExit(main())
