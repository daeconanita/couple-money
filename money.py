import streamlit as st
import pandas as pd
from datetime import date
import gspread
from google.oauth2.service_account import Credentials

st.set_page_config(page_title="情侶共同記帳本", page_icon="💰", layout="centered")

USER_A = "Anita"   # 若改名，記得同步修改試算表第一列的欄位名稱
USER_B = "阿宗"
COL_A = f"{USER_A}實付"
COL_B = f"{USER_B}實付"
COLUMNS = ["日期", "項目", "總金額", COL_A, COL_B, "分帳方式", "狀態", "備註"]

# --- 連線 Google 試算表 ---
@st.cache_resource
def get_worksheet():
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive",
    ]
    creds = Credentials.from_service_account_info(
        st.secrets["gcp_service_account"], scopes=scopes
    )
    client = gspread.authorize(creds)
    sheet_url = st.secrets["sheet_url"]
    return client.open_by_url(sheet_url).sheet1

ws = get_worksheet()

def load_data():
    records = ws.get_all_records()
    if not records:
        return pd.DataFrame(columns=COLUMNS)
    df = pd.DataFrame(records)
    # 確保所有欄位都存在
    for col in COLUMNS:
        if col not in df.columns:
            df[col] = ""
    df = df[COLUMNS]
    df["日期"] = pd.to_datetime(df["日期"]).dt.date
    for num_col in ["總金額", COL_A, COL_B]:
        df[num_col] = pd.to_numeric(df[num_col], errors="coerce").fillna(0)
    return df

def save_data(df):
    save_df = df.copy()
    save_df["日期"] = save_df["日期"].astype(str)
    save_df = save_df.fillna("")
    ws.clear()
    ws.update([COLUMNS] + save_df.values.tolist())

df = load_data()

st.title("💰 共同記帳與分帳小幫手")

# --- 只針對「未結清」計算金額 ---
unsettled_df = df[df["狀態"] == "未結清"] if not df.empty else df

def calculate_balance(dataframe):
    net_b_owes_a = 0.0
    for _, row in dataframe.iterrows():
        a_paid = float(row[COL_A])
        b_paid = float(row[COL_B])
        total = a_paid + b_paid
        split = row["分帳方式"]

        if split == "平分 (50/50)":
            net_b_owes_a += (a_paid - total / 2)
        elif split == f"{USER_A} 全額負擔":
            net_b_owes_a -= b_paid
        elif split == f"{USER_B} 全額負擔":
            net_b_owes_a += a_paid
    return net_b_owes_a

balance = calculate_balance(unsettled_df)
st.subheader("📊 目前結算（僅計算未結清）")

col1, col2 = st.columns(2)
with col1:
    unsettled_spent = unsettled_df["總金額"].sum() if not unsettled_df.empty else 0
    st.metric("未結清總支出", f"${unsettled_spent:,.0f}")
with col2:
    if balance > 0:
        st.metric("結算結果", f"{USER_B} 給 {USER_A} ${balance:,.0f}")
    elif balance < 0:
        st.metric("結算結果", f"{USER_A} 給 {USER_B} ${abs(balance):,.0f}")
    else:
        st.metric("結算結果", "目前兩清 ✨")

if not unsettled_df.empty:
    if st.button("✅ 以上未結清項目，一鍵標記為「已結清」", use_container_width=True):
        df.loc[df["狀態"] == "未結清", "狀態"] = "已結清"
        save_data(df)
        st.success("已全部標記為已結清！")
        st.rerun()

st.divider()

# --- 新增支出表單 ---
st.subheader("➕ 新增一筆支出")
st.caption("💡 兩人合付（例如零錢不夠補貼），直接分別填入各自實付的金額即可！")

with st.form("add_expense_form", clear_on_submit=True):
    c1, c2 = st.columns(2)
    with c1:
        exp_date = st.date_input("日期", value=date.today())
        item = st.text_input("項目", placeholder="例如：晚餐、超市買菜、油錢")
        split_type = st.selectbox(
            "怎麼分？",
            ["平分 (50/50)", f"{USER_A} 全額負擔", f"{USER_B} 全額負擔"]
        )
    with c2:
        a_paid = st.number_input(f"{USER_A} 實付 (NT$)", min_value=0, step=10, value=0)
        b_paid = st.number_input(f"{USER_B} 實付 (NT$)", min_value=0, step=10, value=0)
        note = st.text_input("備註 (選填)", placeholder="例如：零錢不夠先幫忙補")

    submitted = st.form_submit_button("加入記帳", use_container_width=True)
    if submitted:
        total = a_paid + b_paid
        if not item.strip():
            st.warning("請輸入項目名稱！")
        elif total <= 0:
            st.warning(f"請至少在「{USER_A} 實付」或「{USER_B} 實付」填入金額！")
        else:
            new_row = [str(exp_date), item.strip(), total, a_paid, b_paid, split_type, "未結清", note.strip()]
            ws.append_row(new_row)
            st.success(f"已寫入雲端：{item} 總共 ${total}")
            st.rerun()

st.divider()

# --- 歷史紀錄與狀態管理 ---
st.subheader("🧾 支出明細")
if df.empty:
    st.info("目前還沒有記帳紀錄喔！")
else:
    filter_option = st.radio("顯示範圍", ["只看未結清", "全部紀錄", "只看已結清"], horizontal=True)
    if filter_option == "只看未結清":
        filtered_df = df[df["狀態"] == "未結清"]
    elif filter_option == "只看已結清":
        filtered_df = df[df["狀態"] == "已結清"]
    else:
        filtered_df = df

    if filtered_df.empty:
        st.info(f"目前沒有「{filter_option}」的紀錄。")
    else:
        display_df = filtered_df.sort_values(by="日期", ascending=False).reset_index()
        st.dataframe(display_df.drop(columns=["index"]), use_container_width=True, hide_index=True)

        with st.expander("管理單筆紀錄（標記結清 / 改回未結清 / 刪除）"):
            options = [
                f"[{row['狀態']}] {row['日期']} | {row['項目']} (${row['總金額']})"
                for _, row in display_df.iterrows()
            ]
            selected_idx = st.selectbox("選擇要管理的項目", range(len(options)), format_func=lambda i: options[i])
            original_index = display_df.loc[selected_idx, "index"]
            current_status = df.loc[original_index, "狀態"]

            b1, b2 = st.columns(2)
            with b1:
                new_status = "已結清" if current_status == "未結清" else "未結清"
                if st.button(f"改為「{new_status}」", use_container_width=True):
                    df.loc[original_index, "狀態"] = new_status
                    save_data(df)
                    st.success(f"已更新為「{new_status}」！")
                    st.rerun()
            with b2:
                if st.button("刪除這筆紀錄", type="primary", use_container_width=True):
                    df = df.drop(index=original_index).reset_index(drop=True)
                    save_data(df)
                    st.success("已刪除！")
                    st.rerun()