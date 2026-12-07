"""Translate UI modes into checkpoint-native requests without stale score input."""
PURE_MODES={'lyrics_full':'full','lyrics_off':'off'}

def native_request(data,jid):
    mode=data['yue2_mode']
    request={'style':data['prompt'],'lyrics':data['lyrics'],'cot':PURE_MODES.get(mode,mode),'seed':data['seed'],'id':jid}
    if mode not in PURE_MODES:request['abc']=data['abc']
    return request
