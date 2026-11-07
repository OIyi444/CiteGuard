// 数据由已验证 owner 的 Flask route 提供；这里只重用现有 Report renderer。
const savedReportData = document.getElementById("saved-report-data");
renderReport(JSON.parse(savedReportData.textContent), "Report saved to your account.");
