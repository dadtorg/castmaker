""""""
from .graph import build_workflow
from .recipes import DEFAULT_RECIPES_PATH, load_recipes

MODEL_INPUTS={'unet_name','clip_name','vae_name','lora_name','model_name','ckpt_name','bbox_detector','sam_model_name'}

def requirements_for(recipes_path=None):
    nodes=set()
    models={}
    for recipe in load_recipes(recipes_path or DEFAULT_RECIPES_PATH):
        workflow=build_workflow(prompt='A knight carries a shield.',negative='',recipe=recipe,
                                seed=1,width=1184,height=2112)
        for node in workflow.values():
            kind=node['class_type']
            nodes.add(kind)
            for name,value in node.get('inputs',{}).items():
                if name in MODEL_INPUTS and isinstance(value,str) and value:
                    models.setdefault(kind,{}).setdefault(name,set()).add(value)
    return {'nodes':sorted(nodes),'models':{kind:{name:sorted(values) for name,values in sorted(fields.items())}
            for kind,fields in sorted(models.items())}}

_DROPPED_INPUTS = frozenset({('KSamplerAdvanced', 'seed')})

def readiness_problems(workflow, info):
    """"""
    from .validate import workflow_problems
    checked = {nid: {**node, 'inputs': {key: value for key, value in (node.get('inputs') or {}).items()
                                        if (node.get('class_type'), key) not in _DROPPED_INPUTS}}
               for nid, node in workflow.items()}
    return workflow_problems(checked, info)

def rpg_problems(info):
    """"""
    if not isinstance(info, dict):
        return ['The ComfyUI node contract must be an object']
    problems = []
    for recipe in load_recipes(DEFAULT_RECIPES_PATH):
        for width, height in ((1184, 2112), (2112, 1184)):
            workflow = build_workflow(prompt='A knight carries a shield.', negative='',
                                      recipe=recipe, seed=1, width=width, height=height)
            problems.extend(f"{recipe['id']} ({width}×{height}): {problem}"
                            for problem in readiness_problems(workflow, info))
    return list(dict.fromkeys(problems))

def rpg_requirements():
    return requirements_for()
