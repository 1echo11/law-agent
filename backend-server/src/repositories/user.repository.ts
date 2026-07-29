import { prisma } from "../lib/prisma";

export async function upsertUserById(userId: string) {
  return prisma.appUser.upsert({
    where: { id: userId },
    update: {},
    create: {
      id: userId,
      browserFingerprintHash: userId,
    },
  });
}
