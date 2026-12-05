import { expect, it } from "vitest";
import { createProjectSchema } from "@/features/projects/forms/create-project/schema";

const valid = {
  title: "A story", description: "A journey home", duration_seconds: "123.4567890123456789",
  language: "English", video_type: "mixed", image: new File(["image"], "reference.png", { type: "image/png" }),
};

it.each([
  { title: "   " }, { title: "a".repeat(121) },
  { description: "   " }, { description: "a".repeat(2001) },
  { language: "   " }, { video_type: "" }, { video_type: "unknown" },
  { duration_seconds: "0" }, { duration_seconds: "0e10" }, { duration_seconds: "-1" },
  { duration_seconds: "NaN" }, { duration_seconds: "Infinity" }, { duration_seconds: "1 second" },
  { image: undefined }, { image: new File([], "empty.png", { type: "image/png" }) },
  { image: new File(["text"], "fake.png", { type: "text/plain" }) },
  { image: new File(["gif"], "animated.gif", { type: "image/gif" }) },
  { image: new File([new Uint8Array(20971521)], "large.png", { type: "image/png" }) },
])("rejects invalid project values: %j", changes => {
  expect(createProjectSchema.safeParse({ ...valid, ...changes }).success).toBe(false);
});

it.each(["image/jpeg", "image/png", "image/webp"])("accepts supported images with precise decimal values: %s", type => {
  const parsed = createProjectSchema.parse({ ...valid, title: " A story ", image: new File(["image"], "reference", { type }) });
  expect(parsed.title).toBe("A story");
  expect(parsed.duration_seconds).toBe(valid.duration_seconds);
});
