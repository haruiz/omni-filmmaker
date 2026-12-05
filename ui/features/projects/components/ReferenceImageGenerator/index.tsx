"use client";
import { Alert, Button, LinearProgress, Stack, TextField, Typography } from "@mui/material";
import { ImageFilePreview } from "../ImageFilePreview";
import { useReferenceGeneration } from "../../forms/generate-reference";

/** Present a generated reference preview without changing the selected image until accepted. */
export function ReferenceImageGenerator({onSelect,disabled=false}:{onSelect:(file:File)=>void;disabled?:boolean}) {
  const {form,generate,accept,preview,pending,error}=useReferenceGeneration(onSelect);
  return <Stack spacing={2} sx={{border:1,borderColor:"divider",borderRadius:2,p:2}}>
    <Typography variant="subtitle1">Or generate a reference image</Typography>
    <TextField label="Image generation prompt" multiline minRows={3} {...form.register("prompt")} disabled={disabled||pending} error={Boolean(form.formState.errors.prompt)} helperText={form.formState.errors.prompt?.message ?? "Describe the characters, setting, composition, and visual style."}/>
    <Button type="button" variant="outlined" onClick={()=>void generate()} disabled={disabled||pending} sx={{alignSelf:"start"}}>{pending?"Generating image…":preview?"Regenerate image":"Generate image"}</Button>
    {pending&&<><LinearProgress/><Typography role="status" variant="body2">Creating your preview. This may take a minute.</Typography></>}
    {error&&<Alert severity="error">{error}</Alert>}
    {preview&&<>
      <ImageFilePreview file={preview} alt="Generated reference preview"/>
      <Button type="button" onClick={accept} disabled={disabled||pending} variant="contained">Use this image</Button>
    </>}
    <Typography variant="caption" color="text.secondary">Image generation uses the Google API. Review the preview before using it; saving the project is a separate step.</Typography>
  </Stack>;
}
