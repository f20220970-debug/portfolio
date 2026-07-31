"""Download the transactions into data/.  python src/get_data.py  (~98 MB)"""
import urllib.request
from pathlib import Path

URL = "https://raw.githubusercontent.com/nsethi31/Kaggle-Data-Credit-Card-Fraud-Detection/master/creditcard.csv"
out = Path(__file__).resolve().parents[1] / "data" / "creditcard.csv"
out.parent.mkdir(exist_ok=True)
if out.exists():
    print("data already present")
else:
    print("downloading ~98 MB")
    urllib.request.urlretrieve(URL, out)
    print("saved", out)
