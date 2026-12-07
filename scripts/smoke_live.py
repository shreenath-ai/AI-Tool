"""Exercise actual HTTP + durable worker + numerical detector + local model.
Uses a separate disposable QA database. Never creates an account in the owner's app.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import httpx

ROOT = Path(__file__).resolve().parents[1]
QA = ROOT/'runtime'/'qa'
BASE = 'http://127.0.0.1:8766'
TEXT = '''The review included 24 studies published between 2019 and 2023. The results suggest that the intervention may improve attendance, but they do not establish a causal relationship. Smith and Jones (2023) recommend further trials before wider adoption.

Participants could leave the study at any time without losing access to services. No payment depended on the answers they provided. The consent form explained that the project might collect incomplete results if people withdrew before the final interview. The team recorded its methods so independent reviewers could assess the evidence and identify limitations.'''

def wait_job(client, job):
    deadline = time.monotonic()+240
    while time.monotonic()<deadline:
        result = client.get('/api/jobs/'+job).raise_for_status().json()
        if result['state'] not in ('queued','running'):
            assert result['state'] in ('succeeded','partial'), result.get('error')
            return result
        time.sleep(.5)
    raise RuntimeError('Smoke job deadline exceeded')

def main():
    QA.mkdir(parents=True,exist_ok=True)
    env = os.environ.copy()
    env['WRITINGLAB_DATA'] = str(QA)
    # Share only the local model authentication file, not documents or accounts.
    (QA/'model.key').write_text((ROOT/'runtime'/'model.key').read_text())
    try:
        running = httpx.get(BASE+'/health',timeout=2,trust_env=False).json().get('mode') == 'local_research_beta'
    except Exception:
        running = False
    if not running:
        processes = []
        for label, args in [('web',['-m','uvicorn','writinglab.main:app','--host','127.0.0.1','--port','8766','--no-access-log']),('worker',['-m','writinglab.worker'])]:
            with (QA/(label+'-out.log')).open('wb') as stdout, (QA/(label+'-error.log')).open('wb') as stderr:
                p=subprocess.Popen([sys.executable,*args],cwd=ROOT,env=env,stdout=stdout,stderr=stderr,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
            processes.append({'kind':label,'pid':p.pid})
        (QA/'services.json').write_text(json.dumps(processes))
    with httpx.Client(base_url=BASE,headers={'Origin':BASE},timeout=30,trust_env=False) as client:
        for _ in range(40):
            try:
                client.get('/health').raise_for_status()
                break
            except httpx.HTTPError:
                time.sleep(.5)
        auth={'name':'qa_reviewer','password':'disposable-local-qa-password'}
        if client.get('/api/me').json()['setup_required']:
            response=client.post('/api/setup',json=auth)
        else:
            response=client.post('/api/login',json=auth)
        response.raise_for_status()
        client.headers['X-CSRF-Token']=response.json()['csrf']
        docs=[]
        for title in ('Synthetic pilot report','Authorised synthetic reference'):
            info=client.post('/api/documents',files={'file':('sample.txt',TEXT.encode(),'text/plain')},data={'title':title}).raise_for_status().json()
            wait_job(client,info['job_id'])
            client.post('/api/versions/'+info['version_id']+'/confirm',json={'reviewed':True,'english':True}).raise_for_status()
            docs.append(info)
        print('Live upload, worker extraction and review passed.',flush=True)
        job=client.post('/api/analyses',json={'version_id':docs[0]['version_id'],'reference_ids':[docs[1]['version_id']]}).raise_for_status().json()['job_id']
        analysis=wait_job(client,job)
        assert analysis['result']['similarity']['coverage']==100
        assert analysis['result']['detector']['scored_words'] > 0
        assert any('score' in p for p in analysis['result']['detector']['passages'])
        assert not analysis['result']['detector']['categorical_flags_enabled']
        print('Real detector and exact-source analysis passed.',flush=True)
        ex=client.get('/api/versions/'+docs[0]['version_id']).json()['extraction']
        end=ex['blocks'][0]['end']
        job=client.post('/api/revisions',json={'version_id':docs[0]['version_id'],'start':0,'end':end,'protected':['24','2019','2023']}).raise_for_status().json()['job_id']
        revision=wait_job(client,job)
        assert revision['result']['revised']
        refused=client.post('/api/revisions/'+job+'/accept',json={'reviewed':False})
        assert refused.status_code==422
        accepted=client.post('/api/revisions/'+job+'/accept',json={'reviewed':True,'acknowledge_changes':True}).raise_for_status().json()
        assert accepted['version_id']!=docs[0]['version_id']
        assert client.get('/api/versions/'+docs[0]['version_id']).json()['extraction']['text']==TEXT
        assert client.get('/api/jobs/'+job+'/export').status_code==200
        report={'status':'passed','scope':'synthetic local live smoke only','analysis_job':analysis['id'],
                'detector':analysis['result']['detector']['model']['version'],'similarity_coverage':100,
                'rewriter_seconds':revision['result']['seconds'],'revision_changes':revision['result']['preservation']['changes'],
                'immutable_original':True,'review_enforced':True,'revised_version':accepted['version_id'],
                'qa_url':BASE,'production_owner_account_untouched':True}
        folder=ROOT/'runtime'/'verification'
        folder.mkdir(exist_ok=True)
        (folder/'live-smoke.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
        print('Live local rewrite, review gate, new version and export passed.',flush=True)
        print('Isolated QA instance available at '+BASE,flush=True)

if __name__=='__main__':
    main()
