from datetime import datetime, timedelta
from alpaca.data.enums import DataFeed, OptionsFeed
from alpaca.data.historical.option import OptionHistoricalDataClient
from alpaca.data.historical.stock import StockHistoricalDataClient
from alpaca.data.requests import OptionChainRequest, StockBarsRequest
from alpaca.data.timeframe import TimeFrame
import numpy as np
import pandas as pd
import streamlit as st


@st.cache_data(ttl=60)
def scan_alpaca(tickers_list, max_contract_ask, days_to_exp, key, secret):
  stock_client = StockHistoricalDataClient(key, secret)
  option_client = OptionHistoricalDataClient(key, secret)
  end_dt = datetime.now() - timedelta(minutes=16)

  req_1h = StockBarsRequest(
      symbol_or_symbols=tickers_list,
      timeframe=TimeFrame.Hour,
      start=end_dt - timedelta(days=25),
      end=end_dt,
      feed=DataFeed.IEX,
  )
  req_1d = StockBarsRequest(
      symbol_or_symbols=tickers_list,
      timeframe=TimeFrame.Day,
      start=end_dt - timedelta(days=45),
      end=end_dt,
      feed=DataFeed.IEX,
  )

  bars_1h = stock_client.get_stock_bars(req_1h).df
  bars_1d = stock_client.get_stock_bars(req_1d).df
  signals, contracts = [], []

  for sym in tickers_list:
    try:
      if sym not in bars_1h.index.get_level_values(
          0
      ) or sym not in bars_1d.index.get_level_values(0):
        continue
      df_1h = bars_1h.xs(sym, level=0).copy()
      df_1d = bars_1d.xs(sym, level=0).copy()

      df_1d["Prev_Close"] = df_1d["close"].shift(1)
      df_1h["Date_Key"] = df_1h.index.tz_convert("America/New_York").normalize()
      df_1d["Date_Key"] = df_1d.index.tz_convert("America/New_York").normalize()

      df = df_1h.merge(
          df_1d[["Date_Key", "Prev_Close"]], on="Date_Key", how="left"
      )
      df.index = df_1h.index
      df.dropna(inplace=True)
      if len(df) < 16:
        continue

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
      price, angle, accel, prev_c = (
          latest["close"],
          latest["Gann_Angle"],
          latest["Acceleration"],
          latest["Prev_Close"],
      )

      direction = "محايد"
      if price > prev_c and angle >= 45.0 and accel > 0:
        direction = "Call 🟢"
      elif price < prev_c and angle <= -45.0 and accel < 0:
        direction = "Put 🔴"

      signals.append({
          "السهم": sym,
          "السعر ($)": round(price, 2),
          "زاوية جان": f"{angle:.1f}°",
          "التسارع": round(accel, 3),
          "الحالة": direction,
      })

      if direction != "محايد" or abs(angle) >= 35.0:
        target_type = "Call" if accel >= 0 else "Put"
        opt_req = OptionChainRequest(
            underlying_symbol=sym,
            feed=OptionsFeed.INDICATIVE,
            strike_price_gte=price * 0.85,
            strike_price_lte=price * 1.15,
            expiration_date_gte=datetime.now().strftime("%Y-%m-%d"),
            expiration_date_lte=(
                datetime.now() + timedelta(days=days_to_exp)
            ).strftime("%Y-%m-%d"),
        )
        chain = option_client.get_option_chain(opt_req)
        for contract_sym, snap in chain.items():
          if snap.latest_quote and snap.greeks:
            ask = snap.latest_quote.ask_price or 0
            bid = snap.latest_quote.bid_price or 0
            c_type = "Call" if "C" in contract_sym[-9:] else "Put"
            if (
                c_type == target_type
                and 0 < ask <= max_contract_ask
                and bid > 0
            ):
              contracts.append({
                  "السهم": sym,
                  "رمز العقد": contract_sym,
                  "النوع": c_type,
                  "التكلفة ($)": round(ask * 100, 2),
                  "Delta": round(abs(snap.greeks.delta or 0), 3),
                  "IV %": round((snap.implied_volatility or 0) * 100, 1),
              })
    except Exception:
      continue

  df_s = pd.DataFrame(signals)
  df_c = pd.DataFrame(contracts)
  if not df_c.empty:
    df_c.sort_values(
        by=["Delta", "التكلفة ($)"], ascending=[False, True], inplace=True
    )
  return df_s, df_c
