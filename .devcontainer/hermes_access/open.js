'use strict'
const api = globalThis.browser || chrome
const app = 'https://fluffy-disco-xr9x5v466q99h9qw-8765.app.github.dev'
let opening

async function joinHermes() {
  // Scope lookup to our own origin and window. Never reload a conversation or
  // navigate a tab away from the identity provider during authentication.
  const tabs = await api.tabs.query({currentWindow:true, url:app+'/*'})
  const matches = tabs.filter(tab => {
    if (!tab.url) return false
    const url = new URL(tab.url)
    return url.origin===app && ['/home','/home/','/entry','/'].includes(url.pathname)
  })
  const tab = matches.find(item => item.active) || matches[0]
  if (tab) {
    await api.tabs.update(tab.id, {active:true})
    return
  }
  await api.tabs.create({url:app+'/entry', active:true})
}

function openHermes() {
  if (!opening) opening = joinHermes().finally(() => { opening = undefined })
  return opening
}

api.action.onClicked.addListener(openHermes)
