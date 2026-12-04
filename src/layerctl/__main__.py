"""python3 -m layerctl の入口。layers shim (St1b で exec に切替) と
python3 -m layerctl.tui の双方と同じ tui.main 経路へ流す。
"""
from .tui import main

if __name__ == "__main__":
    raise SystemExit(main())
