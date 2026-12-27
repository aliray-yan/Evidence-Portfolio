"""After scoring, measure whether any generated region could cover the participants."""
import json
from pathlib import Path

from . import reviewer_exchange_regions as study
from .exchange_camera_visibility import actor_boxes
from .exchange_result_file import publish
from .exchange_sources import digest


OUTPUT = study.DATA / 'reviewer-region-coverage-20261209.json'


def contains_actors(box, actors):
    return all(box[0] <= study.center(p)[0] <= box[2] and
               box[1] <= study.center(p)[1] <= box[3] for p in actors)


def run():
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT)
    head=json.loads(study.HEAD.read_text())
    result=json.loads(study.RESULT.read_text())
    if digest(study.HEAD)!=result['head_sha256'] or head['code_sha256']!=digest(Path(study.__file__)):
        raise ValueError('Frozen model or region algorithm has changed')
    predictions={w['recording']:w for w in result['windows']}
    windows=[]
    for row,hashes,geometry in study.pose.source_rows():
        if row['split'] != 'dev':
            continue
        pred=predictions[row['name']]
        ex=study.source_example(row,hashes)
        options=ex['options']
        choice=study.choose(options,head['selector'])
        if (list(choice) if choice else None)!=pred['region'] or ex['indices']!=pred['indices']:
            raise ValueError('Could not reproduce the original region choice')
        actors=actor_boxes(row,ex['indices'][4],geometry)
        candidates=[box for box,_ in options]
        rank=None
        if candidates and len(actors)>=2:
            scores=study.scores(head['selector'],[x for _,x in options])
            ordered=sorted(range(len(candidates)),key=lambda i:-scores[i])
            rank=next((rank for rank,i in enumerate(ordered,1) if contains_actors(candidates[i],actors)),None)
        if (rank==1 if len(actors)>=2 else None) != pred['actors_covered']:
            raise ValueError('Region coverage does not reproduce the original result')
        windows.append(dict(recording=row['name'],source_label=row['label'],flag=pred['flag'],
                            candidates=len(candidates),actor_reference_available=len(actors)>=2,
                            best_covering_rank=rank))
    if set(predictions)!={w['recording'] for w in windows}:
        raise ValueError('Incomplete diagnostic')
    summary={}
    for label,name in [(1,'transfer'),(0,'ordinary_contact')]:
        known=[w for w in windows if w['source_label']==label and w['actor_reference_available']]
        ranks=[w['best_covering_rank'] for w in known if w['best_covering_rank'] is not None]
        summary[name]=dict(with_reference=len(known),possible=len(ranks),top_one=ranks.count(1),
                           top_three=sum(i<=3 for i in ranks),top_five=sum(i<=5 for i in ranks))
    publish(OUTPUT,dict(source_result_sha256=digest(study.RESULT),code_sha256=digest(Path(__file__)),
                        summary=summary,windows=windows),indent=2)
    print(json.dumps(summary))


if __name__=='__main__':
    run()
