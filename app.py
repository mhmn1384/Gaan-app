from datetime import datetime, timedelta
from alpaca.data.historical.option import OptionHistoricalDataClient
from alpaca.data.historical.stock import StockHistoricalDataClient
from alpaca.data.requests import OptionChainRequest, StockBarsRequest
from alpaca.data.timeframe import TimeFrame
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

# إعداد الصفحة لتناسب شاشة الآيفون
st.set_page_config(
    page_title="Gann-Taylor Quant Terminal", layout="wide", page_icon="📈"
)

st.title("⚡ منصة جان-تايلور المباشرة (الأسهم والأوبشن)")

# القائمة الجانبية لإدخال مفاتيح Alpaca والإعدادات
with st.sidebar:
  st.header("🔑 مفاتيح الربط (Alpaca API)")
  api_key = st.text_input(
      "API Key", type="password", value=st.secrets.get("ALPACA_API_KEY", "")
  )
  secret_key = st.text_input(
      "Secret Key",
      type="password",
      value=st.secrets.get("ALPACA_SECRET_KEY", ""),
  )

  st.divider()
  ticker = st.text_input("رمز السهم (Ticker)", value="SPY").upper()
  refresh_btn = st.button("🔄 تحديث البيانات المباشرة", use_container_width=True)

if not api_key or not secret_key:
  st.warning(
      "يرجى إدخال مفاتيح Alpaca API في القائمة الجانبية (أو إضافتها في Secrets)"
      " لبدء البث المباشر."
  )
  st.stop()


# دالة سحب البيانات وحساب نموذج جان-تايلور
@st.cache_data(ttl=60)  # تحديث الكاش كل 60 ثانية
def fetch_and_compute(symbol, key, secret):
  stock_client = StockHistoricalDataClient(key, secret)
  option_client = OptionHistoricalDataClient(key, secret)

  end_dt = datetime.now()
  start_1h = end_dt - timedelta(days=30)
  start_1d = end_dt - timedelta(days=60)

  # 1. سحب بيانات الساعة واليومي من Alpaca
  req_1h = StockBarsRequest(
      symbol_or_symbols=symbol, timeframe=TimeFrame.Hour, start=start_1h
  )
  req_1d = StockBarsRequest(
      symbol_or_symbols=symbol, timeframe=TimeFrame.Day, start=start_1d
  )

  df_1h = stock_client.get_stock_bars(req_1h).df.reset_index(level=0, drop=True)
  df_1d = stock_client.get_stock_bars(req_1d).df.reset_index(level=0, drop=True)

  # 2. إزاحة اليومي الآمنة (نقطة ارتكاز جان)
  df_1d["Prev_Close"] = df_1d["close"].shift(1)
  df_1h["Date_Key"] = df_1h.index.tz_convert("America/New_York").normalize()
  df_1d["Date_Key"] = df_1d.index.tz_convert("America/New_York").normalize()

  df = df_1h.merge(df_1d[["Date_Key", "Prev_Close"]], on="Date_Key", how="left")
  df.index = df_1h.index
  df.drop(columns=["Date_Key"], inplace=True)

  # 3. حسابات جان وتايلور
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
  df["Taylor_Forecast"] = df["close"] + df["Velocity"] + 0.5 * df["Acceleration"]

  df["Signal"] = (
      (df["close"] > df["Prev_Close"])
      & (df["Gann_Angle"] >= 45.0)
      & (df["Acceleration"] > 0)
  )
  df.dropna(inplace=True)

  # 4. سحب سلسلة عقود الخيارات (Options Chain) القريبة من السعر الحالي
  current_price = df["close"].iloc[-1]
  opt_req = OptionChainRequest(
      underlying_symbol=symbol,
      strike_price_gte=current_price * 0.97,
      strike_price_lte=current_price * 1.03,
      expiration_date_gte=end_dt.strftime("%Y-%m-%d"),
      expiration_date_lte=(end_dt + timedelta(days=14)).strftime("%Y-%m-%d"),
  )
  chain = option_client.get_option_chain(opt_req)

  options_list = []
  for contract_sym, snap in chain.items():
    if snap.latest_quote and snap.greeks:
      options_list.append({
          "العقد": contract_sym,
          "النوع": "Call" if "C" in contract_sym[-9:] else "Put",
          "Bid": snap.latest_quote.bid_price,
          "Ask": snap.latest_quote.ask_price,
          "Delta": round(snap.greeks.delta, 3),
          "Gamma": round(snap.greeks.gamma, 4),
          "IV %": round((snap.implied_volatility or 0) * 100, 1),
      })

  df_options = pd.DataFrame(options_list)
  return df, df_options


try:
  df, df_opts = fetch_and_compute(ticker, api_key, secret_key)
  latest = df.iloc[-1]

  # بطاقات المؤشرات السريعة أعلى شاشة الآيفون
  c1, c2, c3, c4 = st.columns(4)
  c1.metric("السعر الحالي", f"${latest['close']:.2f}")
  c2.metric("زاوية جان", f"{latest['Gann_Angle']:.1f}°", delta="الهدف ≥ 45°")
  c3.metric("تسارع تايلور", f"{latest['Acceleration']:.3f}")
  c4.metric(
      "توقع الشمعة القادمة",
      f"${latest['Taylor_Forecast']:.2f}",
      delta=f"{latest['Taylor_Forecast'] - latest['close']:.2f}",
  )

  # تنبيه حالة الإشارة
  if latest["Signal"]:
    st.success(
        "🟢 إشارة دخول نشطة: السعر فوق ارتكاز الأمس + زاوية جان ≥ 45° + تسارع"
        " زمني موجب!"
    )
  else:
    st.info("⚪ وضع المراقبة: شروط الزاوية والتسارع غير مكتملة حالياً.")

  # الرسم البياني التفاعلي
  fig = go.Figure()
  fig.add_trace(
      go.Candlestick(
          x=df.index[-40:],
          open=df["open"][-40:],
          high=df["high"][-40:],
          low=df["low"][-40:],
          close=df["close"][-40:],
          name="السعر",
      )
  )
  fig.add_trace(
      go.Scatter(
          x=df.index[-40:],
          y=df["Prev_Close"][-40:],
          mode="lines",
          name="ارتكاز الأمس (Gann)",
          line=dict(color="orange", dash="dash"),
      )
  )
  fig.update_layout(
      height=380,
      margin=dict(l=10, r=10, t=30, b=10),
      xaxis_rangeslider_visible=False,
  )
  st.plotly_chart(fig, use_container_width=True)

  # قسم عقود الخيارات (Options Chain)
  st.subheader(f"🎯 عقود الأوبشن المقترحة لـ {ticker} (أقرب 14 يوم)")
  if not df_opts.empty:
    # تصفية العقود حسب اتجاه الإشارة (Call إذا كان التسارع موجب، و Put إذا كان سالب)
    suggested_type = "Call" if latest["Acceleration"] > 0 else "Put"
    st.caption(
        f"بناءً على تسارع تايلور الحالي، الأولوية لعقود: **{suggested_type}**"
    )
    st.dataframe(
        df_opts[df_opts["النوع"] == suggested_type].head(10),
        use_container_width=True,
        hide_index=True,
    )
  else:
    st.write(
        "لا توجد عقود خيارات متاحة حالياً في هذا النطاق أو السوق مغلق (تأكد من"
        " تفعيل بيانات Options في حساب Alpaca)."
    )

except Exception as e:
  st.error(f"حدث خطأ أثناء الاتصال بـ Alpaca: {e}")

