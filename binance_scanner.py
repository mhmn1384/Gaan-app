import numpy as np
import pandas as pd
import requests
import streamlit as st

@st.cache_data(ttl=30)
def scan_binance(pairs_list, tf, capital):
  spot_signals, opt_contracts = [], []
  base_url = "https://binance.vision"

  for sym in pairs_list:
    try:
      r_tf = requests.get(
          base_url, params={"symbol": sym, "interval": tf, "limit": 50}, timeout=5
      ).json()
      r_1d = requests.get(
          base_url,
          params={"symbol": sym, "interval": "1d", "limit": 5},
          timeout=5,
      ).json()

      if not isinstance(r_tf, list) or len(r_tf) < 20:
        continue

      cols = ["open_time", "open", "high", "low", "close", "volume"]
      df = pd.DataFrame([x[:6] for x in r_tf], columns=cols).astype(float)
      prev_daily_close = float(r_1d[-2][4])

      tr = np.maximum(
          df["high"] - df["low"],
          np.maximum(
              abs(df["high"] - df["close"].shift(1)),
              abs(df["low"] - df["close"].shift(1)),
          ),
      )
      df["Gann_Scale"] = tr.rolling(14).mean().replace(0, np.nan)
      df["Velocity"] = df["close"].diff()
      df["Acceleration"] = df["Velocity"].diff()
      df["Gann_Angle"] = np.degrees(np.arctan(df["Velocity"] / df["Gann_Scale"]))
      df.dropna(inplace=True)

      latest = df.iloc[-1]
      price, angle, accel = (
          latest["close"],
          latest["Gann_Angle"],
          latest["Acceleration"],
      )

      status = "محايد"
      if price > prev_daily_close and angle >= 45.0 and accel > 0:
        status = "صعود (Call / Long) 🟢"
      elif price < prev_daily_close and angle <= -45.0 and accel < 0:
        status = "هبوط (Put / Short) 🔴"

      qty = (
          round(capital / price, 4) if price >= 1 else round(capital / price, 1)
      )
      spot_signals.append({
          "الزوج": sym,
          "السعر (USDT)": price,
          "زاوية جان": f"{angle:.1f}°",
          "التسارع": round(accel, 5),
          f"الكمية بـ {capital}$": qty,
          "الحالة": status,
      })
    except Exception:
      continue

  try:
    opt_res = requests.get(
        "https://binance.com", timeout=5
    ).json()
    if isinstance(opt_res, list):
      for item in opt_res:
        ask = float(item.get("askPrice", 0))
        bid = float(item.get("bidPrice", 0))
        vol = float(item.get("volume", 0))
        sym_opt = item.get("symbol", "")
        if 0 < ask <= capital and bid > 0 and vol > 0:
          opt_contracts.append({
              "عقد الأوبشن": sym_opt,
              "النوع": "Call" if sym_opt.endswith("-C") else "Put",
              "سعر العقد (Ask)": ask,
              f"الكمية بـ {capital}$": round(capital / ask, 2),
              "الحجم": round(vol, 2),
          })
  except Exception:
    pass

  return pd.DataFrame(spot_signals), pd.DataFrame(opt_contracts)

