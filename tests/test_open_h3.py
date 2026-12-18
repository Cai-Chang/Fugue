import json
from pathlib import Path
import pytest
from app.h3_resolution import HD,NATIVE,ENABLED_HD,dimensions,computed_size
from app.video_backend import VideoRequest,prepare
from app.open_h3_graph import build_graph

def test_highres_requires_models_and_acceptance(tmp_path,monkeypatch):
    from app.video_backend import highres_ready
    config=tmp_path/'config.json';model=tmp_path/'models-ready';accepted=tmp_path/'accepted'
    config.write_text(json.dumps({'verified':str(model),'accepted':str(accepted)}))
    monkeypatch.setenv('FUGUE_OPEN_H3_CONFIG',str(config))
    assert not highres_ready()
    model.touch();assert not highres_ready()
    accepted.touch();assert highres_ready()

@pytest.mark.parametrize('resolution',ENABLED_HD)
@pytest.mark.parametrize('ratio',['16:9','9:16','1:1','4:3','3:4'])
def test_delivery_geometry_and_routing(ratio,resolution):
    w,h=dimensions(ratio,resolution);cw,ch=computed_size(ratio,resolution)
    assert min(w,h)==HD[resolution]
    assert cw%32==ch%32==0 and 0<=cw-w<32 and 0<=ch-h<32
    assert prepare(VideoRequest(prompt='A cup',ratio=ratio,resolution=resolution),lambda _:None)['resolution']==resolution

def test_fixed_graph_keeps_lora_and_audio_mask_separate(tmp_path):
    base={k:{'class_type':'Loader','inputs':{}} for k in ['model','clip','video_vae','audio_vae']}
    (tmp_path/'start_end.json').write_text(json.dumps(base))
    resources=dict(lora='refiner',curve='sharp',curve_table='table',latent_upscaler='up',fast_vae='fast')
    g=build_graph(tmp_path,dict(ratio='16:9',resolution='1080P',prompt='A cup',draft='/private/draft-768p.mp4',seed=42),'private/output',resources)
    assert g['upscale']['inputs']['height']==1088
    assert g['crop']['inputs']['height']==1080 and g['crop']['inputs']['y']==4
    assert g['av']['inputs']['audio_mode']=='silence (reference)'
    assert g['guider']['inputs']['model']==['sparse',0]
    assert g['sparse']['inputs']['model']==['refiner',0]
    assert 'audio' not in g['video']['inputs'] # Original audio muxed outside the graph.

@pytest.mark.parametrize('resolution',NATIVE)
def test_native_options_remain_valid(resolution):
    assert prepare(VideoRequest(prompt='native',resolution=resolution),lambda _:None)['resolution']==resolution


def test_4k_is_not_enabled():
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as exc:prepare(VideoRequest(prompt="disabled",resolution="4K"),lambda _:None)
    assert exc.value.status_code==422
