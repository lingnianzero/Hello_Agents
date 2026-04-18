import streamlit as st
import requests
from datetime import datetime
from typing import Dict, Any

st.set_page_config(
    page_title="🪙 Bitcoin Price Tracker",
    page_icon="₿",
    layout="centered",
    initial_sidebar_state="collapsed"
)

API_URL = "https://api.coingecko.com/api/v3/simple/price"
PARAMS = {"ids": "bitcoin", "vs_currencies": "usd", "include_24hr_change": "true"}
TIMEOUT = 10

def set_custom_styles():
    st.markdown("""
    <style>
    .main-title { text-align: center; font-size: 2.5rem; font-weight: bold; color: #F7931A; margin-bottom: 1rem; }
    .price-card { background: linear-gradient(135deg, #1a1a2e 0%, #16213e 100%); padding: 2rem; border-radius: 15px; text-align: center; box-shadow: 0 4px 15px rgba(0, 0, 0, 0.3); margin: 1rem 0; }
    .price-text { font-size: 3rem; font-weight: bold; color: #ffffff; }
    .positive { color: #00C853; font-size: 1.5rem; font-weight: bold; }
    .negative { color: #FF5252; font-size: 1.5rem; font-weight: bold; }
    .timestamp { text-align: center; color: #888888; font-size: 0.9rem; margin-top: 1rem; }
    .stButton > button { width: 100%; background: linear-gradient(135deg, #F7931A 0%, #FFB74D 100%); color: white; border: none; padding: 0.8rem; font-size: 1.1rem; font-weight: bold; border-radius: 10px; }
    .error-message { background-color: #FFEBEE; border: 1px solid #FF5252; border-radius: 10px; padding: 1rem; color: #C62828; text-align: center; }
    .cache-warning { background-color: #FFF3E0; border: 1px solid #FF9800; border-radius: 10px; padding: 0.5rem; color: #E65100; text-align: center; margin-bottom: 1rem; }
    </style>
    """, unsafe_allow_html=True)

@st.cache_data(show_spinner=False)
def fetch_bitcoin_price(_refresh_key: int = 0) -> Dict[str, Any]:
    try:
        response = requests.get(API_URL, params=PARAMS, timeout=TIMEOUT)
        response.raise_for_status()
        data = response.json()
        return {"success": True, "price": data["bitcoin"]["usd"], "change_24h": data["bitcoin"].get("usd_24h_change", 0), "timestamp": datetime.now()}
    except Exception as e:
        return {"success": False, "error": str(e)}

def main():
    set_custom_styles()
    st.markdown('<p class="main-title">🪙 Bitcoin Price Tracker</p>', unsafe_allow_html=True)
    st.markdown("---")
    
    if 'refresh_counter' not in st.session_state:
        st.session_state.refresh_counter = 0
    
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        if st.button("🔄 Refresh Price", use_container_width=True):
            st.session_state.refresh_counter += 1
    
    with st.spinner("正在获取比特币价格..."):
        result = fetch_bitcoin_price(st.session_state.refresh_counter)
    
    if result["success"]:
        st.session_state.cached_data = result
        price, change = result["price"], result["change_24h"]
        change_amount = price * (change / 100)
        symbol, css_class, sign = ("▲", "positive", "+") if change >= 0 else ("▼", "negative", "")
        st.markdown(f"""
        <div class="price-card">
            <div style="color: #888888;">Current Price (USD)</div>
            <div class="price-text">${price:,.2f}</div>
            <div class="{css_class}" style="margin-top: 1rem;">{symbol} ${abs(change_amount):,.2f} ({sign}{change:.2f}%)</div>
        </div>
        <p class="timestamp">Last updated: {result["timestamp"].strftime("%Y-%m-%d %H:%M:%S")}</p>
        """, unsafe_allow_html=True)
    else:
        st.markdown(f'<div class="error-message">⚠️ {result["error"]}</div>', unsafe_allow_html=True)
        if 'cached_data' in st.session_state:
            st.markdown('<div class="cache-warning">📌 显示的是缓存数据</div>', unsafe_allow_html=True)
            cached = st.session_state.cached_data
            price, change = cached["price"], cached["change_24h"]
            change_amount = price * (change / 100)
            symbol, css_class, sign = ("▲", "positive", "+") if change >= 0 else ("▼", "negative", "")
            st.markdown(f"""
            <div class="price-card">
                <div style="color: #888888;">Current Price (USD)</div>
                <div class="price-text">${price:,.2f}</div>
                <div class="{css_class}" style="margin-top: 1rem;">{symbol} ${abs(change_amount):,.2f} ({sign}{change:.2f}%)</div>
            </div>
            <p class="timestamp">Last updated: {cached["timestamp"].strftime("%Y-%m-%d %H:%M:%S")}</p>
            """, unsafe_allow_html=True)
    
    st.markdown("---")
    st.markdown("<div style='text-align: center; color: #888888; font-size: 0.8rem;'>数据来源: CoinGecko API</div>", unsafe_allow_html=True)

if __name__ == "__main__":
    main()