"""Portable prompt/reference package. Accept only locally compiled results."""
import copy
import io
import json
from pathlib import Path
import zipfile
import re
from . import layout_guide

ROOT=Path(__file__).resolve().parent
REFERENCE_ROOT=(ROOT/'reference_images').resolve()


def build(result,figure_id=''):
    figures=result.get('figures',[])
    if figure_id:
        figures=[f for f in figures if f['id']==figure_id]
        if not figures:raise ValueError('指定视图不存在。')
    portable=copy.deepcopy(result)
    portable['figures']=copy.deepcopy(figures)
    if figure_id:
        selected=portable['figures'][0]
        portable['selected_figure_id']=selected['id']
        for key in ('figure_strategy','visual_contract','prompt','edit_prompt'):
            if key in selected:portable[key]=copy.deepcopy(selected[key])
    buf=io.BytesIO();seen=set();sources={}
    for name in ('paper_manifest.json','isca_manifest.json','commercial_manifest.json'):
        path=REFERENCE_ROOT/name
        if path.is_file():
            for item in json.loads(path.read_text(encoding='utf-8')).get('items',[]):sources[item['path']]=item.get('source_url','')
    sources['architecture/nvidia-hopper-sm-official.png']='https://developer.nvidia.com/blog/nvidia-hopper-architecture-in-depth/'
    with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as archive:
        for f in portable['figures']:
            if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',f['id']):raise ValueError('视图 ID 无效。')
            folder='figures/'+f['id']+'/'
            archive.writestr(folder+'prompt.txt',f.get('generation_prompt',f['prompt']))
            if f.get('reader_intent'):
                archive.writestr(folder+'reader-intent.json',json.dumps(f['reader_intent'],ensure_ascii=False,indent=2))
            archive.writestr(folder+'contract.txt',f['prompt'])
            archive.writestr(folder+'caption.txt',f['caption'])
            archive.writestr(folder+'edit-prompt.txt',f['edit_prompt'])
            if f.get('review_task'):
                archive.writestr(folder+'review-prompt.txt',f['review_task']['prompt'])
                archive.writestr(folder+'review-manifest.json',json.dumps({k:v for k,v in f['review_task'].items() if k!='prompt'},ensure_ascii=False,indent=2))
            if f.get('diagram_design'):
                archive.writestr(folder+'diagram-design.json',json.dumps(f['diagram_design'],ensure_ascii=False,indent=2))
            if f.get('visual_contract'):
                archive.writestr(folder+'visual-contract.json',json.dumps(f['visual_contract'],ensure_ascii=False,indent=2))
            if f.get('figure_strategy'):
                archive.writestr(folder+'figure-strategy.json',json.dumps(f['figure_strategy'],ensure_ascii=False,indent=2))
            if f.get('behavior_plan'):
                archive.writestr(folder+'semantic-plan.json',json.dumps(f['behavior_plan'],ensure_ascii=False,indent=2))
            guide=layout_guide.render(result,f)
            if guide:
                guide_name = 'composition-guide.png' if f.get('representation') in {'product_render', 'system_illustration'} else 'layout-guide.png'
                archive.writestr(folder+guide_name,guide)
                f['layout_guide']=folder+guide_name
                for image_input in f.get('generation_inputs',[]):
                    if image_input.get('role') in {'target_structure', 'composition_reference'}:image_input['source']=f['layout_guide']
            if f.get('render_brief'):
                archive.writestr(folder+'render-brief.json',json.dumps(f['render_brief'],ensure_ascii=False,indent=2))
                for step in f.get('generation_steps', []):
                    if re.fullmatch(r'[a-z][a-z0-9_-]{0,39}', step['id']):
                        archive.writestr(folder+step['id']+'-prompt.txt',step['prompt'])
            if f.get('algorithm_flow_plan'):
                archive.writestr(folder+'algorithm-flow-plan.json',json.dumps(f['algorithm_flow_plan'],ensure_ascii=False,indent=2))
            for ref in f.get('reference_images',[]):
                path=Path(ref['path']).resolve()
                if not path.is_relative_to(REFERENCE_ROOT) or path.suffix.lower() not in {'.png','.jpg','.jpeg','.webp'} or not path.is_file():
                    raise ValueError('参考图路径无效。')
                rel='references/'+path.name
                if rel not in seen:archive.write(path,rel);seen.add(rel)
                ref['source_url']=sources.get(path.relative_to(REFERENCE_ROOT).as_posix(),'')
                ref['path']=rel
        archive.writestr('result.json',json.dumps(portable,ensure_ascii=False,indent=2))
        archive.writestr('USE.txt', (
            '优先使用 primary=true 的主图。technical_annex 是可选的精确附图。\n'
            '用 Image Gen 生成最终图片。prompt.txt 是实际生图提示词，contract.txt 用于核对要求。'
            'reader-intent.json 记录想让读者读懂的关系和可见依据。\n'
            '需要结构参考的工程图使用 prompt.txt 和 layout-guide.png，按 generation_inputs 的角色和编号附图。'
            '检查模块归属、标签、端点与方向。若必需的参考图缺失，请先检查布局限制。\n'
            'generation_inputs 为空时直接使用 prompt.txt。算法图按张量形状与依赖关系读图。'
            '位置映射按格核对数值、空白和边界，分阶段视图核对相同对象与每一阶段的变化。\n'
            '商业渲染与系统插画默认一次生成完整图文。composition-guide.png 仅供取景参考，'
            '功能区和器件位置不代表实测几何。分步精修使用实际成图和 refine-prompt.txt。\n'
            '先看成图能否回答阅读问题，再对照 review-manifest.json 和 result.json 核对事实。'
            '采用厂商和论文的表达方法时保留本设计的数量、连接和标识。\n'
        ))
    return buf.getvalue()
