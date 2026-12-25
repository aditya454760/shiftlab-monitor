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


def test_array_trained_sklearn_model_with_extra_columns(artifacts):
    _, df = artifacts
    iris = load_iris()
    features = ['sepal length (cm)', 'petal width (cm)']
    # Trained on a plain array, so the model has no feature_names_in_.
    model = LogisticRegression(max_iter=400).fit(iris.data[:, [0, 3]], iris.target)
    assert not hasattr(model, 'feature_names_in_')
    buf = io.BytesIO(); joblib.dump(model, buf)
    data = df.to_csv(index=False).encode()
    csv, meta = _predict(buf.getvalue(), 'array.joblib', data, 'iris.csv', 'target', 'group', 'id', True, ','.join(features))
    got = pd.read_csv(io.StringIO(csv))
    assert meta['features'] == features
    assert got.prediction.tolist() == model.predict(iris.data[:, [0, 3]]).tolist()
    with pytest.raises(Exception, match='expects 2 features'):
        _predict(buf.getvalue(), 'array.joblib', data, 'iris.csv', 'target', 'group', 'id', True)
    with pytest.raises(Exception, match='expects 2 features'):
        _predict(buf.getvalue(), 'array.joblib', data, 'iris.csv', 'target', 'group', 'id', True, 'sepal length (cm)')
    with pytest.raises(Exception, match='Missing feature columns'):
        _predict(buf.getvalue(), 'array.joblib', data, 'iris.csv', 'target', 'group', 'id', True, 'sepal length (cm),nope')
    with pytest.raises(Exception, match='distinct from ID'):
        _predict(buf.getvalue(), 'array.joblib', data, 'iris.csv', 'target', 'group', 'id', True, 'sepal length (cm),target')


def test_torchscript_inference_and_invalid_float_probabilities():
    import torch
    class LinearLogits(torch.nn.Module):
        def forward(self, x):
            return torch.stack((x[:, 0] * -1, x[:, 0]), dim=1)
    model = torch.jit.trace(LinearLogits(), torch.tensor([[0.2, 1.], [-0.2, 2.]]))
    buf = io.BytesIO(); torch.jit.save(model, buf)
    frame = pd.DataFrame({'age': [0.4, -0.5, 2.], 'income': [1., 2., 3.], 'truth': [1, 0, 1], 'id': ['a', 'b', 'c']})
    csv, meta = _predict(buf.getvalue(), 'classifier.pt', frame.to_csv(index=False).encode(), 'data.csv', 'truth', '', 'id', True, 'age,income')
    got = pd.read_csv(io.StringIO(csv))
    assert got.prediction.tolist() == [1,0,1]
    assert meta['adapter'].startswith('TorchScript')
    with pytest.raises(Exception,match='numeric'):
        broken = frame.copy(); broken['age'] = ['bad']*3
        _predict(buf.getvalue(), 'classifier.pt', broken.to_csv(index=False).encode(), 'data.csv', 'truth', '', 'id', True, 'age,income')


def test_onnx_adapter_mocked_no_runtime_installed(monkeypatch):
    import types
    import numpy as np
    class Input:
        name = 'data'
        type = 'tensor(float)'
        shape = ['batch', 2]
    class Session:
        def __init__(self, data, providers):
            assert providers == ['CPUExecutionProvider']
        def get_inputs(self):
            return [Input()]
        def run(self, outs, feeds):
            x = feeds['data']
            return [np.stack((-x[:,0],x[:,0]),axis=1)]
    monkeypatch.setitem(sys.modules,'onnxruntime',types.SimpleNamespace(InferenceSession=Session))
    df = pd.DataFrame({'a':[-2.,3.], 'b':[1.,2.], 'truth':[0,1]})
    csv, meta = _predict(b'fake-onnx-model', 'model.onnx', df.to_csv(index=False).encode(), 'data.csv','truth','','',True,'a,b')
    got=pd.read_csv(io.StringIO(csv))
    assert got.prediction.tolist()==[0,1]
    assert meta['adapter'].startswith('ONNX Runtime')


def test_real_onnx_runtime_cpu_inference():
    onnx = pytest.importorskip("onnx")
    pytest.importorskip("onnxruntime")
    import numpy as np
    from onnx import helper, TensorProto
    x = helper.make_tensor_value_info("features", TensorProto.FLOAT, [None, 2])
    y = helper.make_tensor_value_info("classes", TensorProto.INT64, [None])
    weights = helper.make_tensor("W", TensorProto.FLOAT, [2,2], [-1., 1., 0., 0.])
    nodes = [helper.make_node("MatMul", ["features","W"], ["scores"]),
             helper.make_node("ArgMax", ["scores"], ["classes"], axis=1, keepdims=0)]
    graph = helper.make_graph(nodes,"test_classifier",[x],[y],[weights])
    mod = helper.make_model(graph,opset_imports=[helper.make_opsetid("",13)])
    mod.ir_version = 8
    onnx.checker.check_model(mod)
    df = pd.DataFrame({"a":[-2.,3.],"b":[1.,2.],"truth":[0,1]})
    csv, meta=_predict(mod.SerializeToString(),"model.onnx",df.to_csv(index=False).encode(),"data.csv","truth","","",True,"a,b")
    got=pd.read_csv(io.StringIO(csv))
    assert got.prediction.tolist()==[0,1]
    assert meta['adapter'].startswith('ONNX')