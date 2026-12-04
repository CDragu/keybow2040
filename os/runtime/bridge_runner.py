"""Capture structured startup/loop failures before the supervisor restarts us."""
import runpy
import diagnostics


def main(run_module=runpy.run_module, report=diagnostics.bridge_event):
    report('starting')
    try:
        run_module('pi.bridge', run_name='__main__', alter_sys=True)
    except BaseException as exc:
        if not isinstance(exc, SystemExit) or exc.code not in (None, 0):
            report('bridge_crash', error_code=10, detail=diagnostics.exception_detail(exc))
        raise


if __name__ == '__main__':
    main()
