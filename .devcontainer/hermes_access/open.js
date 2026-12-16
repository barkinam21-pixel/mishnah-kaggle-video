'use strict'
const api=globalThis.browser||chrome
api.action.onClicked.addListener(()=>api.tabs.create({url:api.runtime.getURL('start.html')}))
