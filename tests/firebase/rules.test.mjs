import { after, before, beforeEach, test } from 'node:test';
import { readFile } from 'node:fs/promises';
import { initializeTestEnvironment, assertFails, assertSucceeds } from '@firebase/rules-unit-testing';

// Never let this suite fall back to a real Firebase project.
if (!process.env.FIRESTORE_EMULATOR_HOST || !process.env.FIREBASE_STORAGE_EMULATOR_HOST) {
  throw new Error('Run npm test in tests/firebase so both local emulators are started.');
}

let environment;
const maximumImageBytes = 2 * 1024 * 1024;
const imageMetadata = { contentType: 'image/png' };
const stablePath = 'users/alice/profile';
const legacyPath = 'users/alice/profile_1729123456789';

before(async () => {
  environment = await initializeTestEnvironment({
    projectId: 'demo-pronunciemos-security',
    firestore: { rules: await readFile(new URL('../../firestore.rules', import.meta.url), 'utf8') },
    storage: { rules: await readFile(new URL('../../storage.rules', import.meta.url), 'utf8') },
  });
});

beforeEach(async () => {
  await environment.clearFirestore();
  await environment.clearStorage();
});

after(async () => {
  await environment?.cleanup();
});

const owner = () => environment.authenticatedContext('alice');
const otherUser = () => environment.authenticatedContext('bob');
const anonymous = () => environment.unauthenticatedContext();
const object = (context, path = stablePath) => context.storage().ref(path);

test('direct Firestore reads and writes are denied for all browser identities', async () => {
  for (const context of [owner(), otherUser(), anonymous()]) {
    const document = context.firestore().doc('user_stats/alice');
    await assertFails(document.get());
    await assertFails(document.set({ uid: 'alice', accuracy_rate: 100 }));
  }
});

test('owner can create, read, replace, and delete each supported profile image type', async () => {
  const image = object(owner());
  for (const contentType of ['image/jpeg', 'image/png', 'image/webp']) {
    await assertSucceeds(image.put(new Uint8Array([1, 2, 3]), { contentType }));
    await assertSucceeds(image.getMetadata());
  }
  await assertSucceeds(image.delete());
});

test('exact 2 MiB images are accepted and larger images are rejected', async () => {
  const image = object(owner());
  await assertSucceeds(image.put(new Uint8Array(maximumImageBytes), imageMetadata));
  await assertFails(image.put(new Uint8Array(maximumImageBytes + 1), imageMetadata));
});

test('empty files, disallowed MIME types, and unintended paths are denied', async () => {
  const image = object(owner());
  await assertFails(image.put(new Uint8Array(0), imageMetadata));
  for (const contentType of ['image/svg+xml', 'image/gif', 'text/html', 'application/octet-stream']) {
    await assertFails(image.put(new Uint8Array([1]), { contentType }));
  }
  for (const path of ['users/alice/other', 'users/alice/nested/profile', 'profile', legacyPath]) {
    await assertFails(object(owner(), path).put(new Uint8Array([1]), imageMetadata));
  }
});

test('anonymous and cross-user access cannot create, read, replace, or delete profiles', async () => {
  await object(owner()).put(new Uint8Array([1]), imageMetadata);
  for (const context of [otherUser(), anonymous()]) {
    const image = object(context);
    await assertFails(image.getMetadata());
    await assertFails(image.put(new Uint8Array([2]), imageMetadata));
    await assertFails(image.delete());
    await assertFails(object(context, 'users/alice/profile_999').put(new Uint8Array([2]), imageMetadata));
  }
});

test('listing profile files is denied even for the owner', async () => {
  await assertFails(owner().storage().ref('users/alice').listAll());
});

test('legacy timestamp image reads and deletes remain owner-only', async () => {
  await environment.withSecurityRulesDisabled(async (context) => {
    await object(context, legacyPath).put(new Uint8Array([1]), imageMetadata);
  });
  for (const context of [otherUser(), anonymous()]) {
    await assertFails(object(context, legacyPath).getMetadata());
    await assertFails(object(context, legacyPath).delete());
  }
  await assertSucceeds(object(owner(), legacyPath).getMetadata());
  await assertFails(object(owner(), legacyPath).put(new Uint8Array([2]), imageMetadata));
  await assertSucceeds(object(owner(), legacyPath).delete());
});
