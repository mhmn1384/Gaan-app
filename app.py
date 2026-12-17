from binance_scanner import scan_binance
import streamlit as st
from us_scanner import scan_alpaca

st.set_page_config(
    page_title="Gann-Taylor Dual Terminal", layout="wide", page_icon="⚡"
)
st.title("⚡ منصة جان-تايلور الشاملة (أسهم + بايننس)")

market_mode = st.radio(
    "اختر السوق النشط:",
    [
        "🇺🇸 الأسهم الأمريكية (Alpaca)",
        "🟡 العملات الرقمية والأوبشن (Binance)",
    ],
    horizontal=True,
)

if "Alpaca" in market_mode:
  with st.sidebar:
    st.header("🔑 مفاتيح Alpaca")
    api_key = st.text_input(
        "API Key", type="password", value=st.secrets.get("ALPACA_API_KEY", "")
    )
    secret_key = st.text_input(
        "Secret Key",
        type="password",
        value=st.secrets.get("ALPACA_SECRET_KEY", ""),
    )
    st.divider()
    budget = st.number_input(
        "رأس المال ($)", min_value=5.0, max_value=500.0, value=24.0, step=1.0
    )
    watchlist_us = st.text_area(
        "قائمة الأسهم",
        value="SOFI, F, INTC, AAL, SNAP, NIO, RIVN, MARA, PLTR, BAC, T, CCL, AMD",
    )
    max_days = st.slider("أقصى مدة للعقد (أيام)", 1, 21, 10)
    st.button("🔄 تحديث الأسهم", use_container_width=True)

  if not api_key or not secret_key:
    st.warning("يرجى حفظ مفاتيح Alpaca في Secrets.")
    st.stop()

  symbols = [s.strip().upper() for s in watchlist_us.split(",") if s.strip()]
  with st.spinner("جاري فحص السوق الأمريكي..."):
    df_sig, df_opts = scan_alpaca(
        symbols, budget / 100.0, max_days, api_key, secret_key
    )

  st.subheader("📊 1. رادار الزوايا والتسارع (الأسهم)")
  if not df_sig.empty:
    df_sig["P"] = df_sig["الحالة"].apply(lambda x: 0 if "محايد" not in x else 1)
    st.dataframe(
        df_sig.sort_values("P").drop(columns=["P"]),
        use_container_width=True,
        hide_index=True,
    )

  st.subheader(f"💎 2. عقود الأوبشن المتاحة (≤ ${budget:.0f})")
  if not df_opts.empty:
    st.dataframe(df_opts.head(15), use_container_width=True, hide_index=True)
  else:
    st.info("لا توجد عقود مطابقة حالياً ضمن الميزانية.")

else:
  with st.sidebar:
    st.header("🟡 إعدادات بايننس")
    budget_usdt = st.number_input(
        "رأس المال (USDT)", min_value=5.0, max_value=10000.0, value=24.0, step=1.0
    )
    watchlist_crypto = st.text_area(
        "أزواج بايننس",
        value="BTCUSDT, ETHUSDT, SOLUSDT, BNBUSDT, XRPUSDT, DOGEUSDT, ADAUSDT, AVAXUSDT, SUIUSDT, PEPEUSDT, LINKUSDT, NEARUSDT",
    )
    tf_crypto = st.selectbox("الإطار الزمني", ["1h", "15m", "4h"], index=0)
    st.button("🔄 تحديث بايننس", use_container_width=True)

  pairs = [s.strip().upper() for s in watchlist_crypto.split(",") if s.strip()]
  with st.spinner("جاري فحص بايننس..."):
    df_b_sig, df_b_opt = scan_binance(pairs, tf_crypto, budget_usdt)

  st.subheader("📊 1. رادار الزوايا والتسارع (بايننس)")
  if not df_b_sig.empty:
    df_b_sig["P"] = df_b_sig["الحالة"].apply(
        lambda x: 0 if "محايد" not in x else 1
    )
    st.dataframe(
        df_b_sig.sort_values("P").drop(columns=["P"]),
        use_container_width=True,
        hide_index=True,
    )

  st.subheader(f"🎯 2. عقود أوبشن بايننس المتاحة (≤ {budget_usdt:.0f} USDT)")
  if not df_b_opt.empty:
    st.dataframe(df_b_opt.head(15), use_container_width=True, hide_index=True)
  else:
    st.info(
        "ملاحظة: خادم الاستضافة قد يحجب واجهة أوبشن بايننس (eapi) جغرافياً، بينما يعمل رادار الأسعار الفورية أعلاه 24/7."
    )
