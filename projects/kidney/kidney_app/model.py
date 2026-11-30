from pathlib import Path
import hashlib
import json
import numpy as np
from catboost import CatBoostRegressor
from .data import FEATURES, training_rows


def train(csv_path, output, iterations=250, seed=42):
    csv_path=Path(csv_path);out=Path(output)
    if out.exists() and any(out.iterdir()):raise ValueError('Choose a new empty model directory')
    df=training_rows(csv_path);patients=np.array(sorted(df.patient_id.unique()));rng=np.random.default_rng(seed);rng.shuffle(patients)
    a=int(len(patients)*.6);b=int(len(patients)*.8)
    split={'train':patients[:a].tolist(),'validation':patients[a:b].tolist(),'test':patients[b:].tolist()}
    sets={k:df[df.patient_id.isin(ids)] for k,ids in split.items()}
    if any(len(v)<10 for v in sets.values()):raise ValueError('Too few rows in patient split')
    model=CatBoostRegressor(iterations=iterations,depth=5,learning_rate=.05,loss_function='RMSE',random_seed=seed,thread_count=2,verbose=False,allow_writing_files=False)
    # NaN is retained as missing; no interpolation or fitting transforms on test.
    model.fit(sets['train'][FEATURES],sets['train'].target,eval_set=(sets['validation'][FEATURES],sets['validation'].target),early_stopping_rounds=35)
    residuals=sets['validation'].target.to_numpy()-model.predict(sets['validation'][FEATURES])
    qlo,qhi=np.quantile(residuals,[.1,.9]);test=sets['test'];pred=model.predict(test[FEATURES]);actual=test.creatinine.to_numpy()*np.exp(test.target)
    forecast=test.creatinine.to_numpy()*np.exp(pred)
    lower=test.creatinine.to_numpy()*np.exp(pred+qlo);upper=test.creatinine.to_numpy()*np.exp(pred+qhi)
    metrics={'mae_mg_dl':float(np.mean(abs(actual-forecast))),'rmse_mg_dl':float(np.sqrt(np.mean((actual-forecast)**2))),
             'persistence_mae_mg_dl':float(np.mean(abs(actual-test.creatinine.to_numpy()))),
             'coverage80':float(np.mean((actual>=lower)&(actual<=upper))),'interval80_width':float(np.mean(upper-lower)),
             'rows':{k:len(v) for k,v in sets.items()},'patients':{k:len(v) for k,v in split.items()}}
    provenance=json.loads(csv_path.with_suffix('.source.json').read_text()) if csv_path.with_suffix('.source.json').exists() else {'kind':'user-data-unverified'}
    out.mkdir(parents=True,exist_ok=True);model.save_model(str(out/'kidney.cbm'))
    np.save(out/'residuals.npy',residuals)
    # Patient bootstrap of model MAE; fixed test set, never used to select parameters.
    bypatient={k:np.mean(abs(g.actual-g.forecast)) for k,g in test.assign(actual=actual,forecast=forecast).groupby('patient_id')}
    means=np.array(list(bypatient.values()));boot=[float(np.mean(rng.choice(means,len(means),replace=True))) for _ in range(500)]
    metrics['patient_mean_mae_ci95']=np.quantile(boot,[.025,.975]).tolist()
    metadata={'features':FEATURES,'step_hours':1,'target':'log(SCr[t+1]/SCr[t])','source':provenance,'seed':seed,
              'model_sha256':hashlib.sha256((out/'kidney.cbm').read_bytes()).hexdigest(),
              'residual_sha256':hashlib.sha256((out/'residuals.npy').read_bytes()).hexdigest(),
              'data_sha256':hashlib.sha256(csv_path.read_bytes()).hexdigest(),'iterations':model.tree_count_,
              'split':split,'metrics':metrics,'clinical_validation':False,
              'uncertainty':'Validation residual bootstrap; one-step marginal intervals, multi-step calibration not established'}
    (out/'model.json').write_text(json.dumps(metadata,indent=2,ensure_ascii=False))
    test.assign(predicted_scr=forecast,actual_scr=actual,lower80=lower,upper80=upper).to_csv(out/'test_predictions.csv',index=False)
    return metadata

class KidneyModel:
    def __init__(self, path):
        path=Path(path);self.info=json.loads((path/'model.json').read_text())
        if self.info['features']!=FEATURES or self.info['step_hours']!=1:raise ValueError('Incompatible model schema')
        for file,key in [('kidney.cbm','model_sha256'),('residuals.npy','residual_sha256')]:
            if hashlib.sha256((path/file).read_bytes()).hexdigest()!=self.info[key]:raise ValueError('Model checksum mismatch')
        self.model=CatBoostRegressor();self.model.load_model(str(path/'kidney.cbm'))
        self.residuals=np.load(path/'residuals.npy',allow_pickle=False)
        if self.residuals.ndim!=1 or not len(self.residuals) or not np.isfinite(self.residuals).all():raise ValueError('Invalid residuals')

    def predict(self, values, random):
        vector=[values[k] for k in FEATURES]
        mean=float(self.model.predict([vector],thread_count=1)[0])
        residual=float(self.residuals[random.randrange(len(self.residuals))])
        return float(values['creatinine']*np.exp(mean+residual))
