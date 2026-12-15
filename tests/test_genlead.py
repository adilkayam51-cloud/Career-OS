from src.genlead import Engine, Contact

def contact(i, lane):
    email=f"careers@fixture{i}.example"
    return Contact(email,f"fixture{i}.example",lane,
                   f"https://fixture{i}.example/jobs","BDM","2026-12-14",email)

def test_rejection_recovery(tmp_path):
    e=Engine(str(tmp_path/'state.db'),'run')
    events=[]
    batches=[(str(b),lambda b=b:[contact(i,'geo' if i%2==0 else 'remote') for i in range(b*10,(b+1)*10)]) for b in range(11)]
    def verify(c):
        i=int(c.employer.split('.')[0][7:])
        return ('rejected','suppressed') if i<60 else ('verified','fixture')
    result=e.run(batches,verify,event=lambda stage,counts:events.append((stage,counts.copy())))
    assert result['complete']
    assert result['discovered']==110
    assert result['rejected']==60
    assert result['verified_geo']==25
    assert result['verified_remote']==25
    assert events[0][0]=='discovered' and events[0][1]['pending']==10
    assert events[0][1]['verified_geo']==0
    e.close()

def test_checkpoint_and_replay(tmp_path):
    p=str(tmp_path/'state.db')
    e=Engine(p,'run',(1,1))
    e.discovery('first',lambda:[contact(0,'geo')])
    e.close()
    e=Engine(p,'run',(1,1))
    def never(): raise AssertionError('replayed batch')
    e.discovery('first',never)
    r=e.run([('second',lambda:[contact(1,'remote')])],lambda c:('verified','fixture'))
    assert r['complete'] and r['discovered']==2
    e.close()

def test_empty_and_budget(tmp_path):
    e=Engine(str(tmp_path/'state.db'),'run',(1,0))
    r=e.run([('empty',lambda:[]),('next',lambda:[contact(0,'geo')])],lambda c:('verified','fixture'),max_batches=1)
    assert not r['complete'] and r['reason']=='batch_budget'
    r=e.run([('empty',lambda:[]),('next',lambda:[contact(0,'geo')])],lambda c:('verified','fixture'),max_batches=1)
    assert r['complete']
    e.close()

def test_pending_does_not_count(tmp_path):
    e=Engine(str(tmp_path/'state.db'),'run',(1,0))
    r=e.run([('first',lambda:[contact(0,'geo')])],lambda c:('pending','stale_suppression'))
    assert not r['complete'] and r['pending']==1
    e.close()

def test_duplicate_across_runs(tmp_path):
    p=str(tmp_path/'state.db')
    for run in ('first','second'):
        e=Engine(p,run,(1,0))
        r=e.run([('batch',lambda:[contact(0,'geo')])],lambda c:('verified','fixture'))
        assert r['complete']==(run=='first')
        e.close()

def test_provider_failure_retry(tmp_path):
    e=Engine(str(tmp_path/'state.db'),'run',(1,0))
    def fail(): raise TimeoutError()
    r=e.run([('batch',fail)],lambda c:('verified','fixture'))
    assert not r['complete'] and r['reason']=='provider_or_stage_error:TimeoutError'
    r=e.run([('batch',lambda:[contact(0,'geo')])],lambda c:('verified','fixture'))
    assert r['complete']
    e.close()

def test_missing_evidence(tmp_path):
    e=Engine(str(tmp_path/'state.db'),'run',(1,0))
    c=Contact('a@fixture.example','fixture.example','geo','https://fixture.example','BDM','2026-12-14','no email')
    r=e.run([('batch',lambda:[c])],lambda c:('verified','fixture'))
    assert r['rejected']==1 and not r['complete']
    e.close()
