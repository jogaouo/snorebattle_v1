"""隱藏背景運算入口；不初始化Pygame或視窗。"""
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))

if __name__=='__main__':
    from snorebattle.ai.worker import main
    main()
