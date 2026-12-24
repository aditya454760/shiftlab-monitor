import io
import sys
from pathlib import Path
import joblib
import pandas as pd
import pytest
from sklearn.datasets import load_iris
from sklearn.linear_model import LogisticRegression
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from model_bridge import app, _predict

@pytest.fixture(scope='module')
def artifacts():
    iris=load_iris(as_frame=True)
    frame=iris.frame.copy()
    frame['id']=[str(i) for i in range(len(frame))]
    frame['group']=['A' if i % 2 else 'B' for i in range(len(frame))]
    model=LogisticRegression(max_iter=400).fit(iris.data, iris.target)
    buf=io.BytesIO();joblib.dump(model,buf)
    return buf.getvalue(),frame

def test_direct_model_inference_and_pending(artifacts):
    model,df=artifacts
    csv,meta=_predict(model,'iris.joblib',df.to_csv(index=False).encode(),'iris.csv','target','group','id',True)
    got=pd.read_csv(io.StringIO(csv))
    assert len(got)==150
    assert (got.prediction == got.actual).mean() > 0.9
    assert meta['pending']==0
    assert got.id.is_unique
    csv,meta=_predict(model,'iris.joblib',df.drop(columns=['target']).to_csv(index=False).encode(),'iris.csv','','group','id',True)
    assert meta['pending']==150
    assert pd.read_csv(io.StringIO(csv)).actual.isna().all()

def test_reject_unsafe_model_and_bad_mapping(artifacts):
    model,df=artifacts
    with pytest.raises(Exception,match='trust'):
        _predict(model,'iris.joblib',df.to_csv(index=False).encode(),'iris.csv',trust_pickle=False)
    with pytest.raises(Exception,match='not found'):
        _predict(model,'iris.joblib',df.to_csv(index=False).encode(),'iris.csv',actual_col='missing',trust_pickle=True)
    with pytest.raises(Exception,match='expects|Missing model features'):
        _predict(model,'iris.joblib',df[['sepal length (cm)','target']].to_csv(index=False).encode(),'iris.csv',actual_col='target',trust_pickle=True)

def test_local_api_browser_style_upload(artifacts):
    model,df=artifacts
    client=TestClient(app,base_url='http://127.0.0.1:8765')
    files={'model':('iris.joblib',model,'application/octet-stream'),'dataset':('iris.csv',df.to_csv(index=False).encode(),'text/csv')}
    data={'actual_column':'target','group_column':'group','id_column':'id','trust_pickle':'true'}
    ok=client.post('/api/predict',files=files,data=data,headers={'origin':'http://127.0.0.1:8765','x-shiftlab-local':'model-import-v1'})
    assert ok.status_code == 200,ok.text
    assert ok.json()['metadata']['rows']==150
    assert 'prediction,actual' in ok.json()['csv']
    blocked=client.post('/api/predict',files=files,data=data,headers={'origin':'https://evil.example','x-shiftlab-local':'model-import-v1'})
    assert blocked.status_code==403
    no_trust=client.post('/api/predict',files=files,data={**data,'trust_pickle':'false'},headers={'origin':'http://127.0.0.1:8765','x-shiftlab-local':'model-import-v1'})
    assert no_trust.status_code==422