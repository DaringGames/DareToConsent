// Older QR codes and invitations use a room fragment on the home page.
function openLegacyInvite() {
  if (/^#[a-z]+(?:-[a-z]+){2}$/i.test(location.hash)) {
    location.replace('/playonline' + location.search + location.hash);
  }
}

window.addEventListener('hashchange', openLegacyInvite);
openLegacyInvite();
