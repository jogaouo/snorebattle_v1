"""遊戲內與背景程序共用的模型建立入口，不依賴外部snorebot。"""
def make_agent(data,seed=0):
    kind=data['kind']
    if kind=='search':
        from .search import SearchPolicy,FormulaSearchObserver,observe
        policy=SearchPolicy(data,seed)
        if data.get('wave_model')=='public_formula':
            if data['role']==0:
                from .snorer_search import ExpertSearchObserver
                return policy,ExpertSearchObserver()
            options=data['rollouts'][data['role']].get('formula',{})
            observe=FormulaSearchObserver(options.get('horizon',24),options.get('discount',.88))
        return policy,observe
    if kind=='formula':
        from .formula import FormulaPolicy,FormulaObserver
        policy=FormulaPolicy(data,seed)
        return policy,FormulaObserver(policy.formula['horizon'],policy.formula['discount'])
    from .expert import observe
    if kind=='expert':
        from .expert import ExpertPolicy
        return ExpertPolicy(data,seed),observe
    if kind=='distilled':
        from .distilled import DistilledPolicy
        return DistilledPolicy(data,seed),observe
    from .environment import observe
    if kind=='beginner':
        from .beginner import BeginnerPolicy
        return BeginnerPolicy(data['role'],seed),observe
    from .policy import Policy
    return Policy(data,seed),observe
