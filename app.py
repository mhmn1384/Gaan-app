from datetime import datetime, timedelta
from alpaca.data.enums import DataFeed, OptionsFeed
from alpaca.data.historical.option import OptionHistoricalDataClient
from alpaca.data.historical.stock import StockHistoricalDataClient
from alpaca.data.requests import OptionChainRequest, StockBarsRequest
from alpaca.data.timeframe import TimeFrame
import numpy as np
import pandas as pd
import streamlit as st

st.set_page_config(
    page_title="Gann-Taylor Options Scanner", layout="wide", page_icon="🎯"
)
st.title("🎯 ماسح الأوبشن الذكي (جان-تايلور)")

# القائمة الجانبية للإعدادات والميزانية
with st.sidebar:
  st.header("🔑 مفاتيح الربط")
  api_key = st.text_input(
      "API Key", type="password", value=st.secrets.get("ALPACA_API_KEY", "")
  )
  secret_key = st.text_input(
      "Secret Key",
      type="password",
      value=st.secrets.get("ALPACA_SECRET_KEY", ""),
  )

  st.divider()
  st.header("💰 إعدادات الماسح والميزانية")
  budget = st.number_input(
      "رأس المال التجريبي للعقد ($)", min_value=5.0, max_value=500.0, value=24.0, step=1.0
  )
  max_ask = budget / 100.0  # لأن كل عقد أوبشن = 100 سهم
  st.caption(f"أقصى سعر مسموح للعقد (Ask): **${max_ask:.2f}**")

  default_tickers = "SOFI, F, INTC, AAL, SNAP, NIO, RIVN, MARA, PLTR, BAC, T, CCL, AMD"
  watchlist_input = st.text_area("قائمة الأسهم للفحص", value=default_tickers)
  max_days = st.slider("أقصى مدة لانتهاء العقد (أيام)", 1, 21, 10)
  scan_btn = st.button("🚀 ابدأ الفحص الآن", use_container_width=True)

if not api_key or not secret_key:
  st.warning("يرجى حفظ مفاتيح Alpaca في Secrets للبدء.")
  st.stop()

symbols = [s.strip().upper() for s in watchlist_input.split(",") if s.strip()]

@st.cache_data(ttl=60)
def scan_market(tickers_list, max_contract_ask, days_to_exp, key, secret):
  stock_client = StockHistoricalDataClient(key, secret)
  option_client = OptionHistoricalDataClient(key, secret)

  end_dt = datetime.now() - timedelta(minutes=16)
  start_1h = end_dt - timedelta(days=25)
  start_1d = end_dt - timedelta(days=45)

  # 1. سحب بيانات جميع الأسهم في طلب واحد سريع
  req_1h = StockBarsRequest(
      symbol_or_symbols=tickers_list,
      timeframe=TimeFrame.Hour,
      start=start_1h,
      end=end_dt,
      feed=DataFeed.IEX,
  )
  req_1d = StockBarsRequest(
      symbol_or_symbols=tickers_list,
      timeframe=TimeFrame.Day,
      start=start_1d,
      end=end_dt,
      feed=DataFeed.IEX,
  )

  bars_1h = stock_client.get_stock_bars(req_1h).df
  bars_1d = stock_client.get_stock_bars(req_1d).df

  signals_summary = []
  matched_contracts = []

  for sym in tickers_list:
    try:
      if sym not in bars_1h.index.get_level_values(0) or sym not in bars_1d.index.get_level_values(0):
        continue

      df_1h = bars_1h.xs(sym, level=0).copy()
      df_1d = bars_1d.xs(sym, level=0).copy()

      # إزاحة اليومي الآمنة
      df_1d["Prev_Close"] = df_1d["close"].shift(1)
      df_1h["Date_Key"] = df_1h.index.tz_convert("America/New_York").normalize()
      df_1d["Date_Key"] = df_1d.index.tz_convert("America/New_York").normalize()

      df = df_1h.merge(df_1d[["Date_Key", "Prev_Close"]], on="Date_Key", how="left")
      df.index = df_1h.index
      df.dropna(inplace=True)
      if len(df) < 16:
        continue

      # حسابات جان وتايلور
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
      price = latest["close"]
      angle = latest["Gann_Angle"]
      accel = latest["Acceleration"]
      prev_c = latest["Prev_Close"]

      # تحديد اتجاه الإشارة
      direction = "محايد"
      if price > prev_c and angle >= 45.0 and accel > 0:
        direction = "Call 🟢"
      elif price < prev_c and angle <= -45.0 and accel < 0:
        direction = "Put 🔴"

      signals_summary.append({
          "السهم": sym,
          "السعر": round(price, 2),
          "زاوية جان": f"{angle:.1f}°",
          "التسارع": round(accel, 3),
          "الحالة": direction,
      })

      # 2. البحث عن عقود أوبشن ضمن الميزانية للأسهم التي أعطت إشارة (أو قريبة جداً)
      if direction != "محايد" or abs(angle) >= 35.0:
        target_type = "Call" if accel >= 0 else "Put"
        opt_req = OptionChainRequest(
            underlying_symbol=sym,
            feed=OptionsFeed.INDICATIVE,
            strike_price_gte=price * 0.85,
            strike_price_lte=price * 1.15,
            expiration_date_gte=datetime.now().strftime("%Y-%m-%d"),
            expiration_date_lte=(datetime.now() + timedelta(days=days_to_exp)).strftime("%Y-%m-%d"),
        )
        chain = option_client.get_option_chain(opt_req)

        for contract_sym, snap in chain.items():
          if snap.latest_quote and snap.greeks:
            ask = snap.latest_quote.ask_price or 0
            bid = snap.latest_quote.bid_price or 0
            c_type = "Call" if "C" in contract_sym[-9:] else "Put"

            # فلتر الميزانية (<= 24$) + فلتر السيولة (bid > 0) + مطابقة الاتجاه
            if c_type == target_type and 0 < ask <= max_contract_ask and bid > 0:
              delta_val = abs(snap.greeks.delta or 0)
              matched_contracts.append({
                  "السهم": sym,
                  "رمز العقد": contract_sym,
                  "النوع": f"{c_type} ({'مؤكد' if direction != 'محايد' else 'مراقبة'})",
                  "سعر العقد": ask,
                  "التكلفة ($)": round(ask * 100, 2),
                  "Delta": round(delta_val, 3),
                  "IV %": round((snap.implied_volatility or 0) * 100, 1),
              })
    except Exception:
      continue

  df_sig = pd.DataFrame(signals_summary)
  df_opts = pd.DataFrame(matched_contracts)
  if not df_opts.empty:
    # ترتيب العقود حسب الأعلى في Delta (الأقرب لتحرك السهم)
    df_opts.sort_values(by=["Delta", "التكلفة ($)"], ascending=[False, True], inplace=True)

  return df_sig, df_opts

with st.spinner(f"جاري فحص {len(symbols)} سهم والبحث عن عقود بتكلفة ≤ ${budget:.0f}..."):
  df_signals, df_contracts = scan_market(symbols, max_ask, max_days, api_key, secret_key)

# عرض ملخص الإشارات
st.subheader("📊 1. رادار الزوايا والتسارع للأسهم")
if not df_signals.empty:
  # وضع الأسهم ذات الإشارة النشطة في الأعلى
  df_signals["Priority"] = df_signals["الحالة"].apply(lambda x: 0 if "محايد" not in x else 1)
  df_signals = df_signals.sort_values("Priority").drop(columns=["Priority"])
  st.dataframe(df_signals, use_container_width=True, hide_index=True)

# عرض العقود المطابقة لميزانية 24 دولار
st.subheader(f"💎 2. أفضل عقود الأوبشن المناسبة لميزانيتك (≤ ${budget:.0f})")
if not df_contracts.empty:
  st.success(f"تم العثور على {len(df_contracts)} عقد متاح ضمن ميزانية ${budget:.0f}!")
  st.dataframe(df_contracts.head(15), use_container_width=True, hide_index=True)
else:
  st.info(
      f"لا توجد عقود نشطة حالياً بتكلفة ≤ ${budget:.0f} تحقق شروط الزاوية، أو أن السوق مغلق حالياً. يمكنك زيادة مدة الانتهاء أو تعديل قائمة الأسهم من القائمة الجانبية."
  )
