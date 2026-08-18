from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
import requests
from bs4 import BeautifulSoup
import os
import re
import urllib.parse
import json
import uvicorn
import time
import base64
from pathlib import Path
from typing import Literal

app = FastAPI()


@app.get("/")
def home():
    return FileResponse(Path(__file__).with_name("index4.html"))


class ScrapeRequest(BaseModel):
    targets: str = Field(min_length=1, max_length=1000)


class LLMRequest(BaseModel):
    api_key: str | None = Field(default=None, max_length=512)
    endpoint_id: str | None = Field(default=None, max_length=256)
    mode: Literal["infer", "strict"]
    system_text: str = Field(min_length=1, max_length=20000)
    user_text: str = Field(min_length=1, max_length=100000)


# ================= 模块一：百度百科底层爬虫 (照片暴力提取版) =================
def scrape_baike_data(query_text):
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8"
    }
    target_url = None

    # 引擎 1：大搜索精准引流
    search_keyword = urllib.parse.quote(query_text + " 百度百科")
    search_url = f"https://www.baidu.com/s?wd={search_keyword}"
    try:
        print(f"[爬虫监控] 正在通过百度大搜索引流: {query_text}")
        search_resp = requests.get(search_url, headers=headers, timeout=20)
        search_resp.raise_for_status()
        search_soup = BeautifulSoup(search_resp.text, 'html.parser')
        for tag in search_soup.find_all(attrs={"mu": True}):
            mu_url = tag.get('mu', '')
            if "baike.baidu.com/item/" in mu_url:
                target_url = mu_url
                print(f"[爬虫监控] 引擎1命中精准链接: {target_url}")
                break
    except Exception as e:
        print(f"[爬虫监控] 百度搜索引流失败，准备转入备用引擎: {e}")

    # 引擎 2：百科站内兜底
    if not target_url:
        print(f"[爬虫监控] 启用备用引擎...")
        parts = query_text.split()
        if len(parts) >= 2:
            name = parts[-1]
            keyword = parts[0].replace("北京市", "").replace("省", "").replace("市", "")
        else:
            name = query_text
            keyword = ""

        safe_name = urllib.parse.quote(name)
        item_url = f"https://baike.baidu.com/item/{safe_name}"

        try:
            response = requests.get(item_url, headers=headers, allow_redirects=True, timeout=20)
            response.raise_for_status()
            response.encoding = 'utf-8'
            soup = BeautifulSoup(response.text, 'html.parser')

            script_match = re.search(r'window\.PAGE_DATA=\s*({.+?})\s*</script>', response.text, re.DOTALL)
            if script_match:
                page_data = json.loads(script_match.group(1))
                lemmas = page_data.get("navigation", {}).get("lemmas", [])

                if lemmas and keyword:
                    for lemma in lemmas:
                        if keyword in lemma.get("lemmaDesc", ""):
                            target_url = f"https://baike.baidu.com/item/{safe_name}/{lemma.get('lemmaId')}"
                            break
                else:
                    desc = page_data.get("lemmaDesc", "")
                    if keyword in desc or keyword in soup.get_text():
                        target_url = response.url
            if not target_url:
                target_url = response.url
        except Exception as e:
            return None, None, f"获取百科链接失败: {str(e)}"

    # ================= 提取正文与照片 =================
    if not target_url:
        return None, None, f"未能在百科找到符合【{query_text}】的准确履历。"

    try:
        if target_url.startswith("http:"):
            target_url = target_url.replace("http:", "https:")

        print(f"[爬虫监控] 最终抓取目标: {target_url}")
        response = requests.get(target_url, headers=headers, timeout=20)
        response.raise_for_status()
        response.encoding = 'utf-8'
        soup = BeautifulSoup(response.text, 'html.parser')

        # --- 📸 核心修复：源码级暴力扫描图片 ---
        img_b64 = None
        try:
            img_url = None

            # 策略1：先在解析好的 HTML 树里直接找百度的图
            img_tag = soup.find('img', src=re.compile(r"bkimg\.cdn\.bcebos\.com/pic/"))
            if img_tag and img_tag.has_attr('src'):
                img_url = img_tag['src']

            # 策略2：如果被 JS 隐藏了，直接对网页的原始字符串进行“暴力正则扫描”
            if not img_url:
                # 兼容正常链接和被 JSON 反斜杠转义的隐藏链接 (\/)
                pic_match = re.search(r'(https:[\/\\]*bkimg\.cdn\.bcebos\.com[\/\\]*pic[\/\\]*[a-zA-Z0-9]+)',
                                      response.text)
                if pic_match:
                    # 剥离多余的转义符，还原纯净 URL
                    img_url = pic_match.group(1).replace('\\/', '/')

            # 如果找到了图片链接，执行下载
            if img_url:
                if img_url.startswith('//'):
                    img_url = 'https:' + img_url

                # 强制加上百科的压缩参数，防止原图太大导致前端加载卡顿
                if "?" not in img_url:
                    img_url += "?x-bce-process=image/resize,m_lfit,limit_1,w_536"

                img_resp = requests.get(img_url, headers=headers, timeout=20)
                content_type = img_resp.headers.get("Content-Type", "")
                if (
                    img_resp.status_code == 200
                    and content_type.startswith("image/")
                    and len(img_resp.content) <= 2_000_000
                ):
                    img_b64 = "data:image/jpeg;base64," + base64.b64encode(img_resp.content).decode('utf-8')
                    print(f"[爬虫监控] ✅ 成功抓取人物照片！")
                else:
                    print(f"[爬虫监控] ❌ 图片请求失败，状态码: {img_resp.status_code}")
            else:
                print("[爬虫监控] ⚠️ 网页源代码中未找到任何百科图片链接")
        except Exception as e:
            print(f"[爬虫监控] ❌ 照片提取过程发生异常: {e}")

        # --- 提取文本 ---
        main_content_div = soup.find('div', class_=re.compile(r"^mainContent"))
        if main_content_div:
            extracted_text = main_content_div.get_text(separator="\n", strip=True)
            extracted_text = re.sub(r'\[\d+(?:[,、-]\d+)*\]', '', extracted_text)
            return extracted_text, img_b64, None
        else:
            return None, img_b64, "网页抓取成功，但未找到正文内容。"
    except Exception as e:
        return None, None, f"网络异常: {str(e)}"


@app.post("/api/scrape")
def api_scrape(req: ScrapeRequest):
    lines = [line.strip() for line in re.split(r'[\n]', req.targets) if line.strip()]
    if not lines:
        return JSONResponse(status_code=400, content={"success": False, "error": "未传入有效目标"})
    if len(lines) > 10:
        return JSONResponse(status_code=400, content={"success": False, "error": "每次最多抓取 10 人"})

    all_raw_texts = []
    all_images = []

    for line in lines:
        raw_text, img_b64, err_msg = scrape_baike_data(line)
        if raw_text:
            all_raw_texts.append(f"【{line} 原始数据】：\n{raw_text}")
        else:
            all_raw_texts.append(f"【{line} 抓取失败】：\n{err_msg}")

        if img_b64:
            person_name = line.split()[-1] if " " in line else line
            all_images.append({"name": person_name, "b64": img_b64})

        time.sleep(0.5)

    combined_raw_text = "\n\n======\n\n".join(all_raw_texts)
    print(f"[后端监控] ✅ 抓取完成，共提取到 {len(all_images)} 张照片。")
    return {"success": True, "content": combined_raw_text, "images": all_images}


# ================= 模块二：大模型代理转发 =================
@app.post("/api/doubao")
def api_doubao(req: LLMRequest):
    api_key = (req.api_key or os.getenv("DOUBAO_API_KEY", "")).strip()
    endpoint_id = (req.endpoint_id or os.getenv("DOUBAO_ENDPOINT_ID", "")).strip()
    if not api_key or not endpoint_id:
        return JSONResponse(
            status_code=400,
            content={"success": False, "error": "请填写豆包 API Key 与接入点 ID"},
        )

    url = "https://ark.cn-beijing.volces.com/api/v3/chat/completions"
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }

    combined_prompt = f"""
    请严格按照系统指令（System Prompt）的要求，对以下真实原始素材进行公文排版处理：

    【百科抓取的真实原始素材】：
    {req.user_text}
    """

    payload = {
        "model": endpoint_id,
        "messages": [
            {"role": "system", "content": req.system_text},
            {"role": "user", "content": combined_prompt},
        ],
        "temperature": 0.1,
    }

    try:
        start_time = time.time()
        response = requests.post(url, headers=headers, json=payload, timeout=(10, 240))
        print(f"[后端监控] 豆包响应耗时: {round(time.time() - start_time, 2)} 秒")
        if not response.ok:
            return JSONResponse(
                status_code=502,
                content={
                    "success": False,
                    "error": f"豆包服务调用失败（HTTP {response.status_code}），请检查 Key 与接入点 ID",
                },
            )

        data = response.json()
        content = data["choices"][0]["message"]["content"]
        content = re.sub(r'<think>[\s\S]*?</think>\n*', '', content)
        return {"success": True, "content": content.strip()}
    except requests.Timeout:
        return JSONResponse(
            status_code=504,
            content={"success": False, "error": "豆包响应超时，请稍后重试"},
        )
    except (requests.RequestException, KeyError, TypeError, ValueError):
        return JSONResponse(
            status_code=502,
            content={"success": False, "error": "豆包服务返回异常，请稍后重试"},
        )


@app.get("/api/health")
def health_check():
    return {"status": "ok"}


if __name__ == "__main__":
    print("🚀 干部履历中转服务器已启动 (双轨排版 + 照片终极抓取版)")
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="info")
