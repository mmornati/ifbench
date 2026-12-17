## playwright-cli recipes

The browser stays open between commands; element refs (`e12`) come from the latest snapshot.

```bash
playwright-cli open http://host/page          # start the browser on a page
playwright-cli goto http://host/other         # navigate
playwright-cli snapshot                       # accessibility tree with element refs
playwright-cli find "Next"                    # search the snapshot for text
playwright-cli click e12                      # click a link or button
playwright-cli fill e15 "text"                # fill an input or textarea
playwright-cli select e18 "Europe/Paris"      # choose a dropdown option
playwright-cli check e20                      # tick a checkbox or radio button
playwright-cli hover e7                       # hover (tooltips appear only on hover)
playwright-cli dialog-accept                  # accept a confirm() dialog
playwright-cli tab-list / tab-select 1        # links with target=_blank open new tabs
playwright-cli eval "document.body.innerText" # page text when the tree is too long
```

Tips: tables can be paginated (look for a Next link or filter first). Content loaded by a
button appears only after the click. Submit forms with their button, then snapshot to
confirm the result.
