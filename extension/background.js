/* Bam bieu tuong extension: mo cong cu trong 1 tab rieng (neu da mo thi chuyen sang tab do). */
const APP = chrome.runtime.getURL("app.html");
chrome.action.onClicked.addListener(async () => {
  const tabs = await chrome.tabs.query({url: APP + "*"});
  if (tabs.length) {
    await chrome.tabs.update(tabs[0].id, {active: true});
    await chrome.windows.update(tabs[0].windowId, {focused: true});
  } else {
    await chrome.tabs.create({url: APP});
  }
});
chrome.runtime.onInstalled.addListener(d => { if (d.reason === "install") chrome.tabs.create({url: APP + "#moi"}); });
