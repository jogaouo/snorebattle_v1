"""Expert觀察保持原樣，只為模擬重建公開波形。"""
from .formula import FormulaObserver
from .search import capture

class ExpertSearchObserver:
    def __init__(self):self.public=FormulaObserver(diagnostics=False,combinations=False)
    def __call__(self,g):
        o=self.public(g)
        position=capture(g,o)
        if not o['blind']:
            known=[(o['x'],o['y'])]+o['future']
            if all(abs(self.public.wave.value(x)-y)<=1e-6*max(1,abs(y)) for x,y in known):
                position.formula=self.public.public_snapshot(g.x)
                o['formula_status']='ready'
        o['_position']=position
        return o
