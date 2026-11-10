// The ownership-checked Flask route supplies the data; reuse the Report renderer. / 数据由已验证账户归属的 Flask 路由提供；此处复用 Report renderer。
const savedReportData = document.getElementById("saved-report-data");
renderReport(JSON.parse(savedReportData.textContent));
