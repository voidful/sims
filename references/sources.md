# 根據

2026-12-26 查閱。方法有爭議或使用者問「這樣準嗎」時再讀。

## 模擬使用者能信到哪裡
- NN/g，Synthetic Users: If, When, and How to Use AI-Generated "Research"：適合準備和找題目，不能取代真人。https://www.nngroup.com/articles/synthetic-users/
- NN/g，Synthetic Users vs. Human Respondents（2026-10）：120 位模擬受訪者的答案集中在十來種說法，604 位真人超過 50 種。https://www.nngroup.com/articles/synthetic-users-vs-human-respondents/
- NN/g，Evaluating AI-Simulated Behavior（2025-08）：抓得到趨勢，抓不到幅度與差異；餵真人訪談比只給人物描述準。https://www.nngroup.com/articles/ai-simulations-studies/
- Kuric 等，What Would GPT Click（arXiv 2605.18302）：12 組首次點擊測試、3,431 筆真人資料，53% 的任務分布和真人顯著不同；加人物設定或思考鏈沒有明顯改善。https://arxiv.org/abs/2605.18302
- UXAgent（arXiv 2504.09407）：用大量代理預演易用性測試，定位是真人測試前的試跑。https://arxiv.org/abs/2504.09407

## 評估方法
- 認知演練的四個問題：https://en.wikipedia.org/wiki/Cognitive_walkthrough
- NN/g，Severity Ratings：頻率、影響、是否持續。https://www.nngroup.com/articles/how-to-rate-the-severity-of-usability-problems/
- NN/g，Competitive Usability Evaluations：選 2–4 個競品做同樣的任務。https://www.nngroup.com/articles/competitive-usability-evaluations/
- GenderMag 五個面向：https://gendermag.org/foundations.php
- Microsoft Inclusive Design：永久、暫時、情境的能力光譜。https://inclusive.microsoft.design/articles/inclusive-101-guidebook

## 文化與在地化
- Evaluating Cultural Adaptability（COLM 2024，GPT-3.5、15 國）：寫明國家有幫助，改用母語提問會變差。模型較舊，當作提醒。https://arxiv.org/abs/2408.06929
- W3C，Personal names around the world：https://www.w3.org/International/questions/qa-personal-names
- W3C，Text size in translation（引用 IBM 的舊數據）：10 個字元以內的英文短字串翻譯後可能到 200–300%。https://www.w3.org/International/articles/article-text-size
- Chrome，IME-safe enter-to-submit：https://developer.chrome.com/docs/modern-web-guidance/guides/forms/ime-safe-enter-submit
- NN/g，International Usability Testing：https://www.nngroup.com/articles/international-usability-testing/

## 參考過的同類 skill 與取用的想法
只取想法，文字與程式都是重寫的。

| 專案 | 取用 |
| --- | --- |
| Taiizor/labrats | 完成條件不告訴受試者；人物的限制由工具執行；把測試造成的問題分開；先說成本；附一個有缺陷的示範站 |
| Kelonwai/claude-skills（testing-with-synthetic-users） | 每輪換角度；乾淨的一輪才算過；環境隔離；提早停就寫未過關 |
| FellipeVieira2/persona-test | 顧客的顧客；人物檔重複使用；發現的狀態跨輪追蹤 |
| ChristoKurian/Synthetic-User-Test | 腳本大群與代理深訪分層 |
| suprenvb/tasmanian-devil | 有假設地弄壞它；重現才算數；依使用者損失排序 |
| travisseh/synthetic-user-feedback | 有疑問時真的去查競品與評論 |
| takechanman1228/claude-persona | 每位獨立呼叫，彼此看不到 |
